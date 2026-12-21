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

// Part E lives in its own module, so that the queries of parts A to D keep
// their context.
pub mod iter_model {
use vstd::prelude::*;
use super::*;
verus! {

// Part E: the iterator model (owner decision of 2026-12-17, item (c)). The
// product keeps a cursor as a node address, a pair index and a height, and
// walks parent links. The model names a node of a `Tree` by its path of edges
// from the root and gives each node its address through `ids`, a function from
// paths to addresses. `names` says that an address cursor points at the node
// of a path; `inj` says that distinct nodes have distinct addresses. That the
// product's child and parent links are the edges of the model tree is the
// reviewed projection of the node condition (`linked`, item 7).
pub struct Cur { pub id: int, pub idx: nat, pub ht: nat }

pub open spec fn npath(t: Tree, h: nat, q: Seq<nat>) -> bool
    decreases q.len(),
{
    q.len() == 0 || (h > 0 && q[0] < t.kids.len()
        && npath(t.kids[q[0] as int], (h - 1) as nat, q.subrange(1, q.len() as int)))
}

pub open spec fn at(t: Tree, q: Seq<nat>) -> Tree
    decreases q.len(),
{
    if q.len() == 0 { t } else { at(t.kids[q[0] as int], q.subrange(1, q.len() as int)) }
}

pub open spec fn names(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>) -> bool {
    npath(t, h, q) && ids(q) == c.id && c.ht + q.len() == h && c.idx < at(t, q).count
}

pub open spec fn live(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> bool {
    exists|q: Seq<nat>| #[trigger] names(t, h, ids, c, q)
}

pub open spec fn inj(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int) -> bool {
    forall|a: Seq<nat>, b: Seq<nat>| #![trigger ids(a), ids(b)]
        npath(t, h, a) && npath(t, h, b) && ids(a) == ids(b) ==> a == b
}

pub proof fn step(t: Tree, h: nat, e: nat, r: Seq<nat>)
    ensures
        npath(t, h, seq![e] + r) == (h > 0 && e < t.kids.len() && npath(t.kids[e as int], (h - 1) as nat, r)),
        at(t, seq![e] + r) == at(t.kids[e as int], r),
{
    let q = seq![e] + r;
    assert(q.subrange(1, q.len() as int) =~= r);
}

pub proof fn push_step(t: Tree, h: nat, q: Seq<nat>, k: nat)
    ensures
        npath(t, h, q.push(k)) == (npath(t, h, q) && q.len() < h && k < at(t, q).kids.len()),
        at(t, q.push(k)) == at(t, q).kids[k as int],
    decreases q.len(),
{
    if q.len() == 0 {
        assert(q.push(k) =~= seq![k] + Seq::<nat>::empty());
        step(t, h, k, Seq::empty());
    } else {
        let r = q.subrange(1, q.len() as int);
        assert(q.push(k) =~= seq![q[0]] + r.push(k));
        assert(q =~= seq![q[0]] + r);
        step(t, h, q[0], r.push(k));
        step(t, h, q[0], r);
        push_step(t.kids[q[0] as int], (h - 1) as nat, r, k);
    }
}

pub proof fn concat_step(t: Tree, h: nat, q: Seq<nat>, r: Seq<nat>)
    requires npath(t, h, q),
    ensures
        q.len() <= h,
        npath(t, h, q + r) == npath(at(t, q), (h - q.len()) as nat, r),
        at(t, q + r) == at(at(t, q), r),
    decreases q.len(),
{
    if q.len() > 0 {
        let s = q.subrange(1, q.len() as int);
        assert(q =~= seq![q[0]] + s);
        assert(q + r =~= seq![q[0]] + (s + r));
        step(t, h, q[0], s);
        step(t, h, q[0], s + r);
        concat_step(t.kids[q[0] as int], (h - 1) as nat, s, r);
    }
}

pub proof fn at_loose(t: Tree, h: nat, q: Seq<nat>)
    requires loose(t, h), npath(t, h, q),
    ensures q.len() <= h, loose(at(t, q), (h - q.len()) as nat),
    decreases q.len(),
{
    if q.len() > 0 {
        let s = q.subrange(1, q.len() as int);
        assert(q =~= seq![q[0]] + s);
        step(t, h, q[0], s);
        at_loose(t.kids[q[0] as int], (h - 1) as nat, s);
    }
}

pub proof fn prefix_step(t: Tree, h: nat, q: Seq<nat>)
    requires npath(t, h, q), q.len() > 0,
    ensures
        npath(t, h, q.subrange(0, q.len() - 1)),
        q[q.len() - 1] < at(t, q.subrange(0, q.len() - 1)).kids.len(),
        at(t, q) == at(t, q.subrange(0, q.len() - 1)).kids[q[q.len() - 1] as int],
{
    let p = q.subrange(0, q.len() - 1);
    assert(q =~= p.push(q[q.len() - 1]));
    push_step(t, h, p, q[q.len() - 1]);
}

/// The edges `Cursor::first` (`last == false`) or `Cursor::last` follow from
/// a node of height `g` down to a leaf.
pub open spec fn down(t: Tree, g: nat, last: bool) -> Seq<nat>
    decreases g,
{
    if g == 0 { seq![] } else {
        let e: nat = if last { t.count } else { 0 };
        seq![e] + down(t.kids[e as int], (g - 1) as nat, last)
    }
}

pub proof fn down_ok(t: Tree, g: nat, last: bool)
    requires loose(t, g),
    ensures npath(t, g, down(t, g, last)), down(t, g, last).len() == g,
    decreases g,
{
    if g > 0 {
        let e: nat = if last { t.count } else { 0 };
        down_ok(t.kids[e as int], (g - 1) as nat, last);
        step(t, g, e, down(t.kids[e as int], (g - 1) as nat, last));
    }
}

/// The parent walk of `Cursor::next` (`back == false`) and `Cursor::prev`.
pub open spec fn climb(t: Tree, q: Seq<nat>, back: bool) -> Option<(Seq<nat>, nat)>
    decreases q.len(),
{
    if q.len() == 0 { None } else {
        let p = q.subrange(0, q.len() - 1);
        let i = q[q.len() - 1];
        if back { if i > 0 { Some((p, (i - 1) as nat)) } else { climb(t, p, back) } }
        else if i < at(t, p).count { Some((p, i)) } else { climb(t, p, back) }
    }
}

pub proof fn climb_ok(t: Tree, h: nat, q: Seq<nat>, back: bool)
    requires loose(t, h), npath(t, h, q),
    ensures match climb(t, q, back) {
        Some((p, i)) => npath(t, h, p) && i < at(t, p).count && p.len() < q.len(),
        None => true,
    },
    decreases q.len(),
{
    if q.len() > 0 {
        let p = q.subrange(0, q.len() - 1);
        prefix_step(t, h, q);
        at_loose(t, h, q);
        at_loose(t, h, p);
        climb_ok(t, h, p, back);
    }
}

/// `Cursor::next` of the cursor at pair `idx` of the node at `q`: the first
/// pair of the subtree right of an internal pair, else the next pair of the
/// leaf, else the first ancestor pair above a last edge.
pub open spec fn m_next(t: Tree, h: nat, q: Seq<nat>, idx: nat) -> Option<(Seq<nat>, nat)> {
    let g = (h - q.len()) as nat;
    if g > 0 {
        let cq = q.push(idx + 1);
        let leaf = cq + down(at(t, cq), (g - 1) as nat, false);
        if at(t, leaf).count == 0 { None } else { Some((leaf, 0nat)) }
    } else if idx + 1 < at(t, q).count {
        Some((q, idx + 1))
    } else {
        climb(t, q, false)
    }
}

/// A next cursor is a pair of the tree and differs from the cursor it came
/// from: a lower height, a higher height or the next index of the same node.
pub proof fn next_ok(t: Tree, h: nat, q: Seq<nat>, idx: nat)
    requires loose(t, h), npath(t, h, q), idx < at(t, q).count,
    ensures match m_next(t, h, q, idx) {
        Some((q2, j)) => npath(t, h, q2) && j < at(t, q2).count
            && (q2.len() != q.len() || (q2 == q && j != idx)),
        None => true,
    },
{
    at_loose(t, h, q);
    let g = (h - q.len()) as nat;
    if g > 0 {
        let cq = q.push(idx + 1);
        push_step(t, h, q, idx + 1);
        at_loose(t, h, cq);
        down_ok(at(t, cq), (g - 1) as nat, false);
        concat_step(t, h, cq, down(at(t, cq), (g - 1) as nat, false));
    } else if idx + 1 >= at(t, q).count {
        climb_ok(t, h, q, false);
    }
}

/// `Cursor::first` and `Cursor::last` of the root (`first_cursor`,
/// `last_cursor`): a pair of the tree when the leaf has one.
pub proof fn ends_ok(t: Tree, h: nat, last: bool)
    requires loose(t, h),
    ensures npath(t, h, down(t, h, last)), down(t, h, last).len() == h,
{
    down_ok(t, h, last);
}


// A node operation in the model gives the new tree, the map `back` from each
// new path to the old path of the same node, and the cursor update that the
// pinned product body (`remove_at`) applies. Addresses do not change:
// `after(ids, back)` gives each new path the address of its old node.
pub open spec fn after(ids: spec_fn(Seq<nat>) -> int, back: spec_fn(Seq<nat>) -> Seq<nat>) -> spec_fn(Seq<nat>) -> int {
    |x: Seq<nat>| ids(back(x))
}

pub open spec fn maps(t2: Tree, t: Tree, h: nat, back: spec_fn(Seq<nat>) -> Seq<nat>) -> bool {
    forall|x: Seq<nat>| #[trigger] npath(t2, h, x) ==> npath(t, h, back(x))
}

pub open spec fn one_one(t2: Tree, h: nat, back: spec_fn(Seq<nat>) -> Seq<nat>) -> bool {
    forall|x: Seq<nat>, y: Seq<nat>| #![trigger back(x), back(y)]
        npath(t2, h, x) && npath(t2, h, y) && back(x) == back(y) ==> x == y
}

proof fn inj_after(t: Tree, t2: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, back: spec_fn(Seq<nat>) -> Seq<nat>)
    requires inj(t, h, ids), maps(t2, t, h, back), one_one(t2, h, back),
    ensures inj(t2, h, after(ids, back)),
{
    assert forall|a: Seq<nat>, b: Seq<nat>| npath(t2, h, a) && npath(t2, h, b)
        && #[trigger] after(ids, back)(a) == #[trigger] after(ids, back)(b) implies a == b by {
        assert(npath(t, h, back(a)) && npath(t, h, back(b)));
        assert(ids(back(a)) == ids(back(b)));
    }
}

proof fn two(t: Tree, h: nat, a: nat, b: nat, r: Seq<nat>)
    ensures
        npath(t, h, seq![a, b] + r) == (h > 1 && a < t.kids.len() && b < t.kids[a as int].kids.len()
            && npath(t.kids[a as int].kids[b as int], (h - 2) as nat, r)),
        at(t, seq![a, b] + r) == at(t.kids[a as int].kids[b as int], r),
{
    assert(seq![a, b] + r =~= seq![a] + (seq![b] + r));
    step(t, h, a, seq![b] + r);
    step(t.kids[a as int], (h - 1) as nat, b, r);
}

/// A path of length at least one or two, taken apart.
proof fn split1(q: Seq<nat>)
    requires q.len() >= 1,
    ensures q =~= seq![q[0]] + q.subrange(1, q.len() as int),
{
}

proof fn split2(q: Seq<nat>)
    requires q.len() >= 2,
    ensures q =~= seq![q[0], q[1]] + q.subrange(2, q.len() as int),
{
}

// `node::merge(p, s, ..)` with the cursor update of `remove_at`: a cursor in
// the right child moves behind the separator in the left child, the separator
// cursor moves to the left child, later parent pairs move down by one.
pub open spec fn merge_back(p: Tree, s: nat) -> spec_fn(Seq<nat>) -> Seq<nat> {
    |q: Seq<nat>| if q.len() == 0 || q[0] < s { q }
        else if q[0] == s {
            if q.len() >= 2 && q[1] > p.kids[s as int].count {
                seq![s + 1, (q[1] - p.kids[s as int].count - 1) as nat] + q.subrange(2, q.len() as int)
            } else { q }
        } else { seq![(q[0] + 1) as nat] + q.subrange(1, q.len() as int) }
}

pub open spec fn merge_fwd(p: Tree, s: nat, q: Seq<nat>) -> Seq<nat> {
    if q.len() == 0 || q[0] <= s { q }
    else if q[0] == s + 1 {
        if q.len() >= 2 { seq![s, q[1] + p.kids[s as int].count + 1] + q.subrange(2, q.len() as int) }
        else { seq![s] }
    } else { seq![(q[0] - 1) as nat] + q.subrange(1, q.len() as int) }
}

pub open spec fn merge_trk(p: Tree, h: nat, s: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> Cur {
    let l = p.kids[s as int].count;
    if c.id == ids(seq![s + 1]) { Cur { id: ids(seq![s]), idx: l + 1 + c.idx, ht: (h - 1) as nat } }
    else if c.id == ids(Seq::empty()) && c.idx == s { Cur { id: ids(seq![s]), idx: l, ht: (h - 1) as nat } }
    else if c.id == ids(Seq::empty()) && c.idx > s { Cur { id: c.id, idx: (c.idx - 1) as nat, ht: c.ht } }
    else { c }
}

proof fn merge_paths(p: Tree, h: nat, s: nat)
    requires loose(p, h), h > 0, s < p.count,
    ensures
        maps(m_merge(p, s), p, h, merge_back(p, s)),
        one_one(m_merge(p, s), h, merge_back(p, s)),
        forall|q: Seq<nat>| npath(p, h, q) && q.len() >= 1 && q != seq![s + 1] ==>
            npath(m_merge(p, s), h, #[trigger] merge_fwd(p, s, q))
            && merge_back(p, s)(merge_fwd(p, s, q)) == q
            && merge_fwd(p, s, q).len() == q.len()
            && at(p, q).count <= at(m_merge(p, s), merge_fwd(p, s, q)).count,
{
    let m = m_merge(p, s);
    let l = p.kids[s as int];
    let r = p.kids[s + 1 as int];
    let mm = m.kids[s as int];
    let back = merge_back(p, s);
    assert(mm.count == l.count + r.count + 1 && mm.kids == l.kids + r.kids);
    assert(m.kids.len() == p.count);
    assert forall|j: int| 0 <= j < s implies m.kids[j] == p.kids[j] by {}
    assert forall|j: int| s < j < m.kids.len() implies m.kids[j] == p.kids[j + 1] by {}
    if h > 1 {
        assert(loose(l, (h - 1) as nat) && loose(r, (h - 1) as nat));
        assert(l.kids.len() == l.count + 1 && r.kids.len() == r.count + 1);
    } else {
        assert(loose(l, 0) && loose(r, 0));
        assert(mm.kids.len() == 0);
    }
    assert forall|x: Seq<nat>| #[trigger] npath(m, h, x) implies npath(p, h, back(x)) by {
        if x.len() > 0 {
            split1(x);
            let x1 = x.subrange(1, x.len() as int);
            step(m, h, x[0], x1);
            if x[0] < s {
                step(p, h, x[0], x1);
            } else if x[0] == s {
                if x.len() >= 2 && x[1] > l.count {
                    split2(x);
                    let x2 = x.subrange(2, x.len() as int);
                    two(m, h, s, x[1], x2);
                    two(p, h, s + 1, (x[1] - l.count - 1) as nat, x2);
                    assert(mm.kids[x[1] as int] == r.kids[x[1] - l.count - 1]);
                } else {
                    if x.len() >= 2 {
                        split2(x);
                        let x2 = x.subrange(2, x.len() as int);
                        two(m, h, s, x[1], x2);
                        two(p, h, s, x[1], x2);
                        assert(mm.kids[x[1] as int] == l.kids[x[1] as int]);
                    } else {
                        step(p, h, s, x1);
                    }
                }
            } else {
                step(p, h, (x[0] + 1) as nat, x1);
            }
        }
    }
    assert forall|x: Seq<nat>| #[trigger] back(x) == back(x) implies merge_fwd(p, s, back(x)) == x by {
        let b = back(x);
        if x.len() > 0 && !(x[0] < s) {
            if x[0] == s {
                if x.len() >= 2 && x[1] > l.count {
                    split2(x);
                    assert(b.subrange(2, b.len() as int) =~= x.subrange(2, x.len() as int));
                    assert(merge_fwd(p, s, b) =~= x);
                }
            } else {
                split1(x);
                assert(b.subrange(1, b.len() as int) =~= x.subrange(1, x.len() as int));
                assert(merge_fwd(p, s, b) =~= x);
            }
        }
    }
    assert forall|x: Seq<nat>, y: Seq<nat>| npath(m, h, x) && npath(m, h, y) && #[trigger] back(x) == #[trigger] back(y)
        implies x == y by {
        assert(merge_fwd(p, s, back(x)) == x);
        assert(merge_fwd(p, s, back(y)) == y);
    }
    assert forall|q: Seq<nat>| npath(p, h, q) && q.len() >= 1 && q != seq![s + 1] implies
        npath(m, h, #[trigger] merge_fwd(p, s, q)) && back(merge_fwd(p, s, q)) == q
        && merge_fwd(p, s, q).len() == q.len()
        && at(p, q).count <= at(m, merge_fwd(p, s, q)).count by {
        split1(q);
        let q1 = q.subrange(1, q.len() as int);
        step(p, h, q[0], q1);
        let x = merge_fwd(p, s, q);
        if q[0] < s {
            step(m, h, q[0], q1);
        } else if q[0] == s {
            step(m, h, s, q1);
            if q.len() >= 2 {
                split2(q);
                let q2 = q.subrange(2, q.len() as int);
                two(p, h, s, q[1], q2);
                two(m, h, s, q[1], q2);
                assert(mm.kids[q[1] as int] == l.kids[q[1] as int]);
            } else {
                assert(q1.len() == 0);
            }
        } else if q[0] == s + 1 {
            assert(q.len() >= 2);
            split2(q);
            let q2 = q.subrange(2, q.len() as int);
            let k = q[1] + l.count + 1;
            two(p, h, s + 1, q[1], q2);
            two(m, h, s, k, q2);
            assert(mm.kids[k as int] == r.kids[q[1] as int]);
            assert(x =~= seq![s, k] + q2);
            assert(back(x) =~= seq![s + 1, q[1]] + q2);
        } else {
            step(m, h, (q[0] - 1) as nat, q1);
            assert(back(x) =~= seq![q[0]] + q1);
        }
    }
}

/// After a merge, every cursor that names a pair other than the moved
/// separator's old place names a pair of the new tree.
pub proof fn merge_live(p: Tree, h: nat, s: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires
        loose(p, h), h > 0, s < p.count,
        p.kids[s as int].count + p.kids[s + 1 as int].count + 1 <= 11,
        inj(p, h, ids), names(p, h, ids, c, q),
    ensures
        live(m_merge(p, s), h, after(ids, merge_back(p, s)), merge_trk(p, h, s, ids, c)),
        inj(m_merge(p, s), h, after(ids, merge_back(p, s))),
        maps(m_merge(p, s), p, h, merge_back(p, s)),
{
    let m = m_merge(p, s);
    let l = p.kids[s as int];
    let r = p.kids[s + 1 as int];
    let back = merge_back(p, s);
    let ids2 = after(ids, back);
    merge_paths(p, h, s);
    inj_after(p, m, h, ids, back);
    let e: Seq<nat> = Seq::empty();
    step(p, h, s, e);
    step(p, h, s + 1, e);
    step(m, h, s, e);
    assert(seq![s] + e =~= seq![s]);
    assert(seq![s + 1] + e =~= seq![s + 1]);
    assert(npath(p, h, e) && npath(m, h, e));
    assert(back(e) == e);
    assert(back(seq![s]) == seq![s]);
    let c2 = merge_trk(p, h, s, ids, c);
    if q == seq![s + 1] {
        assert(names(m, h, ids2, c2, seq![s]));
    } else if q.len() == 0 {
        assert(q == e);
        assert(c.id != ids(seq![s + 1]));
        if c.idx == s {
            assert(names(m, h, ids2, c2, seq![s]));
        } else {
            assert(names(m, h, ids2, c2, e));
        }
    } else {
        assert(c.id != ids(seq![s + 1]));
        assert(c.id != ids(e));
        assert(c2 == c);
        assert(names(m, h, ids2, c2, merge_fwd(p, s, q)));
    }
}


// `node::steal_left(p, s, ..)` with the cursor update of `remove_at`: the last
// pair of the left child moves up to the separator, the separator moves to
// the front of the right child, and with it the left child's last child.
pub open spec fn sl_back(p: Tree, s: nat) -> spec_fn(Seq<nat>) -> Seq<nat> {
    |x: Seq<nat>| if x.len() >= 2 && x[0] == s + 1 {
        if x[1] == 0 { seq![s, p.kids[s as int].count] + x.subrange(2, x.len() as int) }
        else { seq![s + 1, (x[1] - 1) as nat] + x.subrange(2, x.len() as int) }
    } else { x }
}

pub open spec fn sl_fwd(p: Tree, s: nat, q: Seq<nat>) -> Seq<nat> {
    if q.len() >= 2 && q[0] == s && q[1] == p.kids[s as int].count { seq![s + 1, 0nat] + q.subrange(2, q.len() as int) }
    else if q.len() >= 2 && q[0] == s + 1 { seq![s + 1, q[1] + 1] + q.subrange(2, q.len() as int) }
    else { q }
}

pub open spec fn sl_trk(p: Tree, h: nat, s: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> Cur {
    if c.id == ids(seq![s + 1]) { Cur { id: c.id, idx: c.idx + 1, ht: c.ht } }
    else if c.id == ids(Seq::empty()) && c.idx == s { Cur { id: ids(seq![s + 1]), idx: 0, ht: (h - 1) as nat } }
    else if c.id == ids(seq![s]) && c.idx + 1 == p.kids[s as int].count { Cur { id: ids(Seq::empty()), idx: s, ht: h } }
    else { c }
}

// `node::steal_right(p, s, ..)` with the cursor update of `remove_at`.
pub open spec fn sr_back(p: Tree, s: nat) -> spec_fn(Seq<nat>) -> Seq<nat> {
    |x: Seq<nat>| if x.len() >= 2 && x[0] == s && x[1] == p.kids[s as int].count + 1 {
        seq![s + 1, 0nat] + x.subrange(2, x.len() as int)
    } else if x.len() >= 2 && x[0] == s + 1 {
        seq![s + 1, x[1] + 1] + x.subrange(2, x.len() as int)
    } else { x }
}

pub open spec fn sr_fwd(p: Tree, s: nat, q: Seq<nat>) -> Seq<nat> {
    if q.len() >= 2 && q[0] == s + 1 {
        if q[1] == 0 { seq![s, p.kids[s as int].count + 1] + q.subrange(2, q.len() as int) }
        else { seq![s + 1, (q[1] - 1) as nat] + q.subrange(2, q.len() as int) }
    } else { q }
}

pub open spec fn sr_trk(p: Tree, h: nat, s: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> Cur {
    if c.id == ids(Seq::empty()) && c.idx == s { Cur { id: ids(seq![s]), idx: p.kids[s as int].count, ht: (h - 1) as nat } }
    else if c.id == ids(seq![s + 1]) {
        if c.idx == 0 { Cur { id: ids(Seq::empty()), idx: s, ht: h } }
        else { Cur { id: c.id, idx: (c.idx - 1) as nat, ht: c.ht } }
    } else { c }
}

proof fn sl_paths(p: Tree, h: nat, s: nat)
    requires loose(p, h), h > 0, s < p.count, p.kids[s as int].count > 0,
    ensures
        maps(m_steal_left(p, s), p, h, sl_back(p, s)),
        one_one(m_steal_left(p, s), h, sl_back(p, s)),
        forall|q: Seq<nat>| npath(p, h, q) && q.len() >= 2 ==>
            npath(m_steal_left(p, s), h, #[trigger] sl_fwd(p, s, q))
            && sl_back(p, s)(sl_fwd(p, s, q)) == q
            && sl_fwd(p, s, q).len() == q.len()
            && at(p, q) == at(m_steal_left(p, s), sl_fwd(p, s, q)),
{
    let m = m_steal_left(p, s);
    let l = p.kids[s as int];
    let n = p.kids[s + 1 as int];
    let nl = m.kids[s as int];
    let nr = m.kids[s + 1 as int];
    let back = sl_back(p, s);
    assert(m.kids.len() == p.kids.len());
    assert forall|j: int| 0 <= j < p.kids.len() && j != s && j != s + 1 implies m.kids[j] == p.kids[j] by {}
    assert(loose(l, (h - 1) as nat) && loose(n, (h - 1) as nat));
    if h > 1 {
        assert(l.kids.len() == l.count + 1 && n.kids.len() == n.count + 1);
        assert(nl.kids == l.kids.subrange(0, l.count as int));
        assert(nr.kids == seq![l.kids[l.count as int]] + n.kids);
    } else {
        assert(nl.kids.len() == 0 && nr.kids.len() == 0);
    }
    assert forall|x: Seq<nat>| #[trigger] npath(m, h, x) implies npath(p, h, back(x)) by {
        if x.len() >= 2 {
            split2(x);
            let x2 = x.subrange(2, x.len() as int);
            two(m, h, x[0], x[1], x2);
            if x[0] == s + 1 {
                if x[1] == 0 { two(p, h, s, l.count, x2); } else { two(p, h, s + 1, (x[1] - 1) as nat, x2); }
            } else {
                two(p, h, x[0], x[1], x2);
            }
        } else if x.len() == 1 {
            split1(x);
            step(m, h, x[0], x.subrange(1, 1));
            step(p, h, x[0], x.subrange(1, 1));
        }
    }
    assert forall|x: Seq<nat>| npath(m, h, x) implies #[trigger] sl_fwd(p, s, back(x)) == x by {
        if x.len() >= 2 {
            split2(x);
            let x2 = x.subrange(2, x.len() as int);
            let b = back(x);
            two(m, h, x[0], x[1], x2);
            if x[0] == s + 1 {
                assert(b.subrange(2, b.len() as int) =~= x2);
                assert(sl_fwd(p, s, b) =~= x);
            } else if x[0] == s {
                assert(x[1] < l.count);
            }
        }
    }
    assert forall|x: Seq<nat>, y: Seq<nat>| npath(m, h, x) && npath(m, h, y) && #[trigger] back(x) == #[trigger] back(y)
        implies x == y by {
        assert(sl_fwd(p, s, back(x)) == x);
        assert(sl_fwd(p, s, back(y)) == y);
    }
    assert forall|q: Seq<nat>| npath(p, h, q) && q.len() >= 2 implies
        npath(m, h, #[trigger] sl_fwd(p, s, q)) && back(sl_fwd(p, s, q)) == q
        && sl_fwd(p, s, q).len() == q.len() && at(p, q) == at(m, sl_fwd(p, s, q)) by {
        split2(q);
        let q2 = q.subrange(2, q.len() as int);
        two(p, h, q[0], q[1], q2);
        let x = sl_fwd(p, s, q);
        if q[0] == s && q[1] == l.count {
            two(m, h, s + 1, 0, q2);
            assert(back(x) =~= q);
        } else if q[0] == s + 1 {
            two(m, h, s + 1, q[1] + 1, q2);
            assert(back(x) =~= q);
        } else {
            two(m, h, q[0], q[1], q2);
        }
    }
}

pub proof fn steal_left_live(p: Tree, h: nat, s: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires
        loose(p, h), h > 0, s < p.count, p.kids[s as int].count > 0, p.kids[s + 1 as int].count < 11,
        inj(p, h, ids), names(p, h, ids, c, q),
    ensures
        live(m_steal_left(p, s), h, after(ids, sl_back(p, s)), sl_trk(p, h, s, ids, c)),
        inj(m_steal_left(p, s), h, after(ids, sl_back(p, s))),
        maps(m_steal_left(p, s), p, h, sl_back(p, s)),
{
    let m = m_steal_left(p, s);
    let back = sl_back(p, s);
    let ids2 = after(ids, back);
    sl_paths(p, h, s);
    inj_after(p, m, h, ids, back);
    let e: Seq<nat> = Seq::empty();
    step(p, h, s, e);
    step(p, h, s + 1, e);
    step(m, h, s, e);
    step(m, h, s + 1, e);
    assert(seq![s] + e =~= seq![s]);
    assert(seq![s + 1] + e =~= seq![s + 1]);
    assert(npath(p, h, e) && npath(m, h, e));
    assert(back(e) == e && back(seq![s]) == seq![s] && back(seq![s + 1]) == seq![s + 1]);
    let c2 = sl_trk(p, h, s, ids, c);
    if q == seq![s + 1] {
        assert(names(m, h, ids2, c2, q));
    } else if q.len() == 0 {
        assert(q == e);
        assert(c.id != ids(seq![s + 1]));
        if c.idx == s { assert(names(m, h, ids2, c2, seq![s + 1])); } else { assert(names(m, h, ids2, c2, e)); }
    } else if q == seq![s] {
        assert(c.id != ids(seq![s + 1]) && c.id != ids(e));
        if c.idx + 1 == p.kids[s as int].count { assert(names(m, h, ids2, c2, e)); }
        else { assert(names(m, h, ids2, c2, q)); }
    } else if q.len() == 1 {
        split1(q);
        step(p, h, q[0], q.subrange(1, 1));
        step(m, h, q[0], q.subrange(1, 1));
        assert(c.id != ids(seq![s + 1]) && c.id != ids(e) && c.id != ids(seq![s]));
        assert(names(m, h, ids2, c2, q));
    } else {
        assert(c.id != ids(seq![s + 1]) && c.id != ids(e) && c.id != ids(seq![s]));
        assert(names(m, h, ids2, c2, sl_fwd(p, s, q)));
    }
}

proof fn sr_paths(p: Tree, h: nat, s: nat)
    requires loose(p, h), h > 0, s < p.count, p.kids[s + 1 as int].count > 0,
    ensures
        maps(m_steal_right(p, s), p, h, sr_back(p, s)),
        one_one(m_steal_right(p, s), h, sr_back(p, s)),
        forall|q: Seq<nat>| npath(p, h, q) && q.len() >= 2 ==>
            npath(m_steal_right(p, s), h, #[trigger] sr_fwd(p, s, q))
            && sr_back(p, s)(sr_fwd(p, s, q)) == q
            && sr_fwd(p, s, q).len() == q.len()
            && at(p, q) == at(m_steal_right(p, s), sr_fwd(p, s, q)),
{
    let m = m_steal_right(p, s);
    let n = p.kids[s as int];
    let r = p.kids[s + 1 as int];
    let nl = m.kids[s as int];
    let nr = m.kids[s + 1 as int];
    let back = sr_back(p, s);
    assert(m.kids.len() == p.kids.len());
    assert forall|j: int| 0 <= j < p.kids.len() && j != s && j != s + 1 implies m.kids[j] == p.kids[j] by {}
    assert(loose(n, (h - 1) as nat) && loose(r, (h - 1) as nat));
    if h > 1 {
        assert(n.kids.len() == n.count + 1 && r.kids.len() == r.count + 1);
        assert(nl.kids == n.kids.push(r.kids[0]));
        assert(nr.kids == r.kids.subrange(1, r.kids.len() as int));
    } else {
        assert(nl.kids.len() == 0 && nr.kids.len() == 0);
    }
    assert forall|x: Seq<nat>| #[trigger] npath(m, h, x) implies npath(p, h, back(x)) by {
        if x.len() >= 2 {
            split2(x);
            let x2 = x.subrange(2, x.len() as int);
            two(m, h, x[0], x[1], x2);
            if x[0] == s && x[1] == n.count + 1 { two(p, h, s + 1, 0, x2); }
            else if x[0] == s + 1 { two(p, h, s + 1, x[1] + 1, x2); }
            else { two(p, h, x[0], x[1], x2); }
        } else if x.len() == 1 {
            split1(x);
            step(m, h, x[0], x.subrange(1, 1));
            step(p, h, x[0], x.subrange(1, 1));
        }
    }
    assert forall|x: Seq<nat>| npath(m, h, x) implies #[trigger] sr_fwd(p, s, back(x)) == x by {
        if x.len() >= 2 {
            split2(x);
            let x2 = x.subrange(2, x.len() as int);
            let b = back(x);
            if (x[0] == s && x[1] == n.count + 1) || x[0] == s + 1 {
                assert(b.subrange(2, b.len() as int) =~= x2);
                assert(sr_fwd(p, s, b) =~= x);
            }
        }
    }
    assert forall|x: Seq<nat>, y: Seq<nat>| npath(m, h, x) && npath(m, h, y) && #[trigger] back(x) == #[trigger] back(y)
        implies x == y by {
        assert(sr_fwd(p, s, back(x)) == x);
        assert(sr_fwd(p, s, back(y)) == y);
    }
    assert forall|q: Seq<nat>| npath(p, h, q) && q.len() >= 2 implies
        npath(m, h, #[trigger] sr_fwd(p, s, q)) && back(sr_fwd(p, s, q)) == q
        && sr_fwd(p, s, q).len() == q.len() && at(p, q) == at(m, sr_fwd(p, s, q)) by {
        split2(q);
        let q2 = q.subrange(2, q.len() as int);
        two(p, h, q[0], q[1], q2);
        let x = sr_fwd(p, s, q);
        if q[0] == s + 1 {
            if q[1] == 0 { two(m, h, s, n.count + 1, q2); } else { two(m, h, s + 1, (q[1] - 1) as nat, q2); }
            assert(back(x) =~= q);
        } else {
            two(m, h, q[0], q[1], q2);
            if q[0] == s { assert(q[1] <= n.count); }
        }
    }
}

pub proof fn steal_right_live(p: Tree, h: nat, s: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires
        loose(p, h), h > 0, s < p.count, p.kids[s as int].count < 11, p.kids[s + 1 as int].count > 0,
        inj(p, h, ids), names(p, h, ids, c, q),
    ensures
        live(m_steal_right(p, s), h, after(ids, sr_back(p, s)), sr_trk(p, h, s, ids, c)),
        inj(m_steal_right(p, s), h, after(ids, sr_back(p, s))),
        maps(m_steal_right(p, s), p, h, sr_back(p, s)),
{
    let m = m_steal_right(p, s);
    let back = sr_back(p, s);
    let ids2 = after(ids, back);
    sr_paths(p, h, s);
    inj_after(p, m, h, ids, back);
    let e: Seq<nat> = Seq::empty();
    step(p, h, s, e);
    step(p, h, s + 1, e);
    step(m, h, s, e);
    step(m, h, s + 1, e);
    assert(seq![s] + e =~= seq![s]);
    assert(seq![s + 1] + e =~= seq![s + 1]);
    assert(npath(p, h, e) && npath(m, h, e));
    assert(back(e) == e && back(seq![s]) == seq![s] && back(seq![s + 1]) == seq![s + 1]);
    let c2 = sr_trk(p, h, s, ids, c);
    if q.len() == 0 {
        assert(q == e);
        assert(c.id != ids(seq![s + 1]));
        if c.idx == s { assert(names(m, h, ids2, c2, seq![s])); } else { assert(names(m, h, ids2, c2, e)); }
    } else if q == seq![s + 1] {
        assert(c.id != ids(e));
        if c.idx == 0 { assert(names(m, h, ids2, c2, e)); } else { assert(names(m, h, ids2, c2, q)); }
    } else if q.len() == 1 {
        split1(q);
        step(p, h, q[0], q.subrange(1, 1));
        step(m, h, q[0], q.subrange(1, 1));
        assert(c.id != ids(seq![s + 1]) && c.id != ids(e));
        assert(names(m, h, ids2, c2, q));
    } else {
        assert(c.id != ids(seq![s + 1]) && c.id != ids(e));
        assert(names(m, h, ids2, c2, sr_fwd(p, s, q)));
    }
}


// The repair `m_fix(p, i)` with the update of the branch it takes.
pub open spec fn fix_back(p: Tree, i: nat) -> spec_fn(Seq<nat>) -> Seq<nat> {
    if i > 0 && p.kids[i - 1].count + p.kids[i as int].count + 1 > 11 { sl_back(p, (i - 1) as nat) }
    else if i == 0 && 0 < p.count && p.kids[1].count + p.kids[0].count + 1 > 11 { sr_back(p, 0) }
    else { merge_back(p, if i > 0 { (i - 1) as nat } else { 0 }) }
}

pub open spec fn fix_trk(p: Tree, h: nat, i: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> Cur {
    if i > 0 && p.kids[i - 1].count + p.kids[i as int].count + 1 > 11 { sl_trk(p, h, (i - 1) as nat, ids, c) }
    else if i == 0 && 0 < p.count && p.kids[1].count + p.kids[0].count + 1 > 11 { sr_trk(p, h, 0, ids, c) }
    else { merge_trk(p, h, if i > 0 { (i - 1) as nat } else { 0 }, ids, c) }
}

proof fn fix_paths(p: Tree, h: nat, i: nat)
    requires loose(p, h), h > 0, i <= p.count, fix_premises(p, i),
    ensures maps(m_fix(p, i), p, h, fix_back(p, i)), one_one(m_fix(p, i), h, fix_back(p, i)),
{
    if i > 0 && p.kids[i - 1].count + p.kids[i as int].count + 1 > 11 { sl_paths(p, h, (i - 1) as nat); }
    else if i == 0 && 0 < p.count && p.kids[1].count + p.kids[0].count + 1 > 11 { sr_paths(p, h, 0); }
    else { merge_paths(p, h, if i > 0 { (i - 1) as nat } else { 0 }); }
}

proof fn fix_live(p: Tree, h: nat, i: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires loose(p, h), h > 0, i <= p.count, fix_premises(p, i), inj(p, h, ids), names(p, h, ids, c, q),
    ensures live(m_fix(p, i), h, after(ids, fix_back(p, i)), fix_trk(p, h, i, ids, c)),
{
    if i > 0 && p.kids[i - 1].count + p.kids[i as int].count + 1 > 11 { steal_left_live(p, h, (i - 1) as nat, ids, c, q); }
    else if i == 0 && 0 < p.count && p.kids[1].count + p.kids[0].count + 1 > 11 { steal_right_live(p, h, 0, ids, c, q); }
    else { merge_live(p, h, if i > 0 { (i - 1) as nat } else { 0 }, ids, c, q); }
}

/// The repair changes only cursors whose address is one of the node's.
proof fn fix_frame(p: Tree, h: nat, i: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur)
    requires loose(p, h), h > 0, i <= p.count, fix_premises(p, i),
        forall|x: Seq<nat>| #[trigger] npath(p, h, x) ==> ids(x) != c.id,
    ensures fix_trk(p, h, i, ids, c) == c,
{
    let e: Seq<nat> = Seq::empty();
    assert(npath(p, h, e));
    let s: nat = if i > 0 && p.kids[i - 1].count + p.kids[i as int].count + 1 > 11 { (i - 1) as nat }
        else if i == 0 && 0 < p.count && p.kids[1].count + p.kids[0].count + 1 > 11 { 0 }
        else if i > 0 { (i - 1) as nat } else { 0 };
    assert(s < p.count);
    step(p, h, s, e);
    step(p, h, s + 1, e);
    assert(seq![s] + e =~= seq![s]);
    assert(seq![s + 1] + e =~= seq![s + 1]);
    assert(npath(p, h, seq![s]) && npath(p, h, seq![s + 1]));
}

// `node::remove_leaf(leaf, j)` with the update of `remove_at`.
pub open spec fn leaf_trk(j: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> Cur {
    if c.id == ids(Seq::empty()) && c.idx > j { Cur { id: c.id, idx: (c.idx - 1) as nat, ht: c.ht } } else { c }
}

pub open spec fn under(ids: spec_fn(Seq<nat>) -> int, e: nat) -> spec_fn(Seq<nat>) -> int {
    |x: Seq<nat>| ids(seq![e] + x)
}

pub open spec fn lift(e: nat, b: spec_fn(Seq<nat>) -> Seq<nat>) -> spec_fn(Seq<nat>) -> Seq<nat> {
    |x: Seq<nat>| if x.len() > 0 && x[0] == e { seq![e] + b(x.subrange(1, x.len() as int)) } else { x }
}

pub open spec fn compose(f: spec_fn(Seq<nat>) -> Seq<nat>, g: spec_fn(Seq<nat>) -> Seq<nat>) -> spec_fn(Seq<nat>) -> Seq<nat> {
    |x: Seq<nat>| f(g(x))
}

/// `remove_at` below the root in the model: `rem` with the map from new
/// paths to old ones and the update of each tracked cursor.
pub open spec fn rem_back(t: Tree, h: nat, path: Seq<nat>) -> spec_fn(Seq<nat>) -> Seq<nat>
    decreases h,
{
    if h == 0 { |x: Seq<nat>| x } else {
        let e = path[0];
        let rest = path.subrange(1, path.len() as int);
        let c = rem(t.kids[e as int], (h - 1) as nat, rest);
        let u = Tree { count: t.count, kids: t.kids.update(e as int, c) };
        let lb = lift(e, rem_back(t.kids[e as int], (h - 1) as nat, rest));
        if c.count < 5 { compose(lb, fix_back(u, e)) } else { lb }
    }
}

pub open spec fn rem_trk(t: Tree, h: nat, path: Seq<nat>, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> Cur
    decreases h,
{
    if h == 0 { leaf_trk(path[0], ids, c) } else {
        let e = path[0];
        let rest = path.subrange(1, path.len() as int);
        let cc = rem(t.kids[e as int], (h - 1) as nat, rest);
        let u = Tree { count: t.count, kids: t.kids.update(e as int, cc) };
        let lb = lift(e, rem_back(t.kids[e as int], (h - 1) as nat, rest));
        let c1 = rem_trk(t.kids[e as int], (h - 1) as nat, rest, under(ids, e), c);
        if cc.count < 5 { fix_trk(u, h, e, after(ids, lb), c1) } else { c1 }
    }
}

proof fn lift_paths(t: Tree, h: nat, e: nat, c2: Tree, b: spec_fn(Seq<nat>) -> Seq<nat>)
    requires h > 0, e < t.kids.len(),
        maps(c2, t.kids[e as int], (h - 1) as nat, b), one_one(c2, (h - 1) as nat, b),
    ensures
        maps(Tree { count: t.count, kids: t.kids.update(e as int, c2) }, t, h, lift(e, b)),
        one_one(Tree { count: t.count, kids: t.kids.update(e as int, c2) }, h, lift(e, b)),
{
    let u = Tree { count: t.count, kids: t.kids.update(e as int, c2) };
    let lb = lift(e, b);
    assert forall|x: Seq<nat>| #[trigger] npath(u, h, x) implies npath(t, h, lb(x)) by {
        if x.len() > 0 {
            split1(x);
            let x1 = x.subrange(1, x.len() as int);
            step(u, h, x[0], x1);
            if x[0] == e { step(t, h, e, b(x1)); } else { step(t, h, x[0], x1); }
        }
    }
    assert forall|x: Seq<nat>, y: Seq<nat>| npath(u, h, x) && npath(u, h, y) && #[trigger] lb(x) == #[trigger] lb(y)
        implies x == y by {
        if x.len() > 0 { split1(x); step(u, h, x[0], x.subrange(1, x.len() as int)); }
        if y.len() > 0 { split1(y); step(u, h, y[0], y.subrange(1, y.len() as int)); }
        if x.len() > 0 && x[0] == e && y.len() > 0 && y[0] == e {
            let x1 = x.subrange(1, x.len() as int);
            let y1 = y.subrange(1, y.len() as int);
            assert(lb(x).subrange(1, lb(x).len() as int) =~= b(x1));
            assert(lb(y).subrange(1, lb(y).len() as int) =~= b(y1));
            assert(x1 == y1);
            assert(x =~= y);
        } else if x.len() > 0 && x[0] == e {
            assert(lb(x)[0] == e && lb(x).len() > 0);
        } else if y.len() > 0 && y[0] == e {
            assert(lb(y)[0] == e && lb(y).len() > 0);
        }
    }
}

proof fn compose_paths(t3: Tree, t2: Tree, t: Tree, h: nat, f: spec_fn(Seq<nat>) -> Seq<nat>, g: spec_fn(Seq<nat>) -> Seq<nat>)
    requires maps(t2, t, h, f), one_one(t2, h, f), maps(t3, t2, h, g), one_one(t3, h, g),
    ensures maps(t3, t, h, compose(f, g)), one_one(t3, h, compose(f, g)),
{
    assert forall|x: Seq<nat>| #[trigger] npath(t3, h, x) implies npath(t, h, compose(f, g)(x)) by {
        assert(npath(t2, h, g(x)));
    }
    assert forall|x: Seq<nat>, y: Seq<nat>| npath(t3, h, x) && npath(t3, h, y)
        && #[trigger] compose(f, g)(x) == #[trigger] compose(f, g)(y) implies x == y by {
        assert(npath(t2, h, g(x)) && npath(t2, h, g(y)));
        assert(f(g(x)) == f(g(y)));
    }
}

/// The node of the repair: every child valid except the repaired one, which
/// came out of the removal `low`.
proof fn repair_node(t: Tree, h: nat, root: bool, e: nat, c: Tree)
    requires valid(t, h, root), h > 0, e < t.kids.len(), low(c, (h - 1) as nat, false),
    ensures loose(Tree { count: t.count, kids: t.kids.update(e as int, c) }, h),
{
    let u = Tree { count: t.count, kids: t.kids.update(e as int, c) };
    low_is_loose(c, (h - 1) as nat, false);
    assert forall|j: int| 0 <= j < u.kids.len() implies loose(#[trigger] u.kids[j], (h - 1) as nat) by {
        if j != e { valid_is_loose(t.kids[j], (h - 1) as nat, false); }
    }
}

pub proof fn rem_paths(t: Tree, h: nat, root: bool, path: Seq<nat>)
    requires valid(t, h, root), rpath_ok(t, h, path),
    ensures maps(rem(t, h, path), t, h, rem_back(t, h, path)), one_one(rem(t, h, path), h, rem_back(t, h, path)),
    decreases h,
{
    if h == 0 {
        let r = rem(t, h, path);
        assert forall|x: Seq<nat>| #[trigger] npath(r, h, x) implies npath(t, h, rem_back(t, h, path)(x)) by {}
        assert forall|x: Seq<nat>, y: Seq<nat>| npath(r, h, x) && npath(r, h, y)
            && #[trigger] rem_back(t, h, path)(x) == #[trigger] rem_back(t, h, path)(y) implies x == y by {}
    } else {
        let e = path[0];
        let rest = path.subrange(1, path.len() as int);
        let c0 = t.kids[e as int];
        let c = rem(c0, (h - 1) as nat, rest);
        let u = Tree { count: t.count, kids: t.kids.update(e as int, c) };
        rem_paths(c0, (h - 1) as nat, false, rest);
        rem_props(c0, (h - 1) as nat, false, rest);
        let lb = lift(e, rem_back(c0, (h - 1) as nat, rest));
        lift_paths(t, h, e, c, rem_back(c0, (h - 1) as nat, rest));
        if c.count < 5 {
            fix_step(u, h, root, e);
            repair_node(t, h, root, e, c);
            fix_paths(u, h, e);
            compose_paths(m_fix(u, e), u, t, h, lb, fix_back(u, e));
        }
    }
}

proof fn names_in_kid(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires names(t, h, ids, c, q), q.len() > 0,
    ensures
        q =~= seq![q[0]] + q.subrange(1, q.len() as int),
        names(t.kids[q[0] as int], (h - 1) as nat, under(ids, q[0]), c, q.subrange(1, q.len() as int)),
{
    split1(q);
    step(t, h, q[0], q.subrange(1, q.len() as int));
}

/// Tracking below a node changes no cursor outside it.
proof fn rem_frame(t: Tree, h: nat, root: bool, path: Seq<nat>, ids: spec_fn(Seq<nat>) -> int, c: Cur)
    requires valid(t, h, root), rpath_ok(t, h, path),
        forall|x: Seq<nat>| #[trigger] npath(t, h, x) ==> ids(x) != c.id,
    ensures rem_trk(t, h, path, ids, c) == c,
    decreases h,
{
    let e0: Seq<nat> = Seq::empty();
    assert(npath(t, h, e0));
    if h > 0 {
        let e = path[0];
        let rest = path.subrange(1, path.len() as int);
        let c0 = t.kids[e as int];
        let cc = rem(c0, (h - 1) as nat, rest);
        let u = Tree { count: t.count, kids: t.kids.update(e as int, cc) };
        assert forall|x: Seq<nat>| #[trigger] npath(c0, (h - 1) as nat, x) implies under(ids, e)(x) != c.id by {
            step(t, h, e, x);
        }
        rem_frame(c0, (h - 1) as nat, false, rest, under(ids, e), c);
        if cc.count < 5 {
            rem_paths(c0, (h - 1) as nat, false, rest);
            rem_props(c0, (h - 1) as nat, false, rest);
            lift_paths(t, h, e, cc, rem_back(c0, (h - 1) as nat, rest));
            fix_step(u, h, root, e);
            repair_node(t, h, root, e, cc);
            let lb = lift(e, rem_back(c0, (h - 1) as nat, rest));
            assert forall|x: Seq<nat>| #[trigger] npath(u, h, x) implies after(ids, lb)(x) != c.id by {
                assert(npath(t, h, lb(x)));
            }
            fix_frame(u, h, e, after(ids, lb), c);
        }
    }
}

/// Every tracked cursor that does not name the removed pair names a pair
/// after `remove_at` has removed it below the root.
pub proof fn rem_live(t: Tree, h: nat, root: bool, path: Seq<nat>, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires
        valid(t, h, root), rpath_ok(t, h, path), inj(t, h, ids), names(t, h, ids, c, q),
        !(q == path.subrange(0, h as int) && c.idx == path[h as int]),
    ensures live(rem(t, h, path), h, after(ids, rem_back(t, h, path)), rem_trk(t, h, path, ids, c)),
    decreases h, 1nat,
{
    let r = rem(t, h, path);
    let ids2 = after(ids, rem_back(t, h, path));
    let c2 = rem_trk(t, h, path, ids, c);
    if h == 0 {
        rem_leaf_live(t, path, ids, c, q);
    } else {
        let e = path[0];
        let rest = path.subrange(1, path.len() as int);
        let c0 = t.kids[e as int];
        let cc = rem(c0, (h - 1) as nat, rest);
        let u = Tree { count: t.count, kids: t.kids.update(e as int, cc) };
        let cb = rem_back(c0, (h - 1) as nat, rest);
        let lb = lift(e, cb);
        let uids = after(ids, lb);
        let c1 = rem_trk(c0, (h - 1) as nat, rest, under(ids, e), c);
        rem_up(t, h, root, path, ids, c, q);
        if cc.count < 5 {
            let w = choose|w: Seq<nat>| #[trigger] names(u, h, uids, c1, w);
            rem_props(c0, (h - 1) as nat, false, rest);
            rem_paths(c0, (h - 1) as nat, false, rest);
            lift_paths(t, h, e, cc, cb);
            inj_after(t, u, h, ids, lb);
            fix_step(u, h, root, e);
            repair_node(t, h, root, e, cc);
            fix_live(u, h, e, uids, c1, w);
            let w2 = choose|w2: Seq<nat>| #[trigger] names(m_fix(u, e), h, after(uids, fix_back(u, e)), c2, w2);
            assert(names(r, h, ids2, c2, w2));
        }
    }
}

proof fn rem_leaf_live(t: Tree, path: Seq<nat>, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires
        rpath_ok(t, 0, path), names(t, 0, ids, c, q),
        !(q == path.subrange(0, 0) && c.idx == path[0]),
    ensures live(rem(t, 0, path), 0, after(ids, rem_back(t, 0, path)), rem_trk(t, 0, path, ids, c)),
{
    let r = rem(t, 0, path);
    let ids2 = after(ids, rem_back(t, 0, path));
    let c2 = rem_trk(t, 0, path, ids, c);
    assert(q.len() == 0);
    assert(q =~= Seq::<nat>::empty());
    assert(path.subrange(0, 0) =~= q);
    assert(c.idx != path[0]);
    assert(c.id == ids(Seq::<nat>::empty()));
    assert(r.count + 1 == t.count && path[0] < t.count);
    assert(rem_back(t, 0, path)(q) == q);
    assert(c2 == leaf_trk(path[0], ids, c));
    assert(npath(r, 0, q));
    assert(names(r, 0, ids2, c2, q));
}

/// One level up: the cursor after the removal below child `path[0]` names a
/// node of the parent with that child replaced.
proof fn rem_up(t: Tree, h: nat, root: bool, path: Seq<nat>, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires
        h > 0, valid(t, h, root), rpath_ok(t, h, path), inj(t, h, ids), names(t, h, ids, c, q),
        !(q == path.subrange(0, h as int) && c.idx == path[h as int]),
    ensures ({
        let e = path[0];
        let rest = path.subrange(1, path.len() as int);
        let c0 = t.kids[e as int];
        let u = Tree { count: t.count, kids: t.kids.update(e as int, rem(c0, (h - 1) as nat, rest)) };
        live(u, h, after(ids, lift(e, rem_back(c0, (h - 1) as nat, rest))),
            rem_trk(c0, (h - 1) as nat, rest, under(ids, e), c))
    }),
    decreases h, 0nat,
{
    let e = path[0];
    let rest = path.subrange(1, path.len() as int);
    let c0 = t.kids[e as int];
    let cc = rem(c0, (h - 1) as nat, rest);
    let u = Tree { count: t.count, kids: t.kids.update(e as int, cc) };
    let cb = rem_back(c0, (h - 1) as nat, rest);
    let lb = lift(e, cb);
    let uids = after(ids, lb);
    let cids = under(ids, e);
    let c1 = rem_trk(c0, (h - 1) as nat, rest, cids, c);
    if q.len() > 0 && q[0] == e {
        names_in_kid(t, h, ids, c, q);
        let q1 = q.subrange(1, q.len() as int);
        assert(t.kids.len() == t.count + 1);
        kid_inj(t, h, ids, e);
        if q1 == rest.subrange(0, (h - 1) as int) && c.idx == rest[(h - 1) as int] {
            assert(q =~= path.subrange(0, h as int));
        }
        rem_live(c0, (h - 1) as nat, false, rest, cids, c, q1);
        let w1 = choose|w1: Seq<nat>| #[trigger] names(cc, (h - 1) as nat, after(cids, cb), c1, w1);
        step(u, h, e, w1);
        assert(lb(seq![e] + w1) == seq![e] + cb(w1)) by {
            assert((seq![e] + w1).subrange(1, w1.len() + 1 as int) =~= w1);
        }
        assert(names(u, h, uids, c1, seq![e] + w1));
    } else {
        assert forall|x: Seq<nat>| #[trigger] npath(c0, (h - 1) as nat, x) implies cids(x) != c.id by {
            step(t, h, e, x);
            if q.len() > 0 { split1(q); }
        }
        rem_frame(c0, (h - 1) as nat, false, rest, cids, c);
        if q.len() > 0 {
            split1(q);
            let q1 = q.subrange(1, q.len() as int);
            step(t, h, q[0], q1);
            step(u, h, q[0], q1);
        }
        assert(names(u, h, uids, c1, q));
    }
}

proof fn kid_inj(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, e: nat)
    requires inj(t, h, ids), h > 0, e < t.kids.len(),
    ensures inj(t.kids[e as int], (h - 1) as nat, under(ids, e)),
{
    let cids = under(ids, e);
    assert forall|a: Seq<nat>, b: Seq<nat>| npath(t.kids[e as int], (h - 1) as nat, a) && npath(t.kids[e as int], (h - 1) as nat, b)
        && #[trigger] cids(a) == #[trigger] cids(b) implies a == b by {
        step(t, h, e, a);
        step(t, h, e, b);
        assert(seq![e] + a == seq![e] + b);
        assert(a =~= (seq![e] + a).subrange(1, a.len() + 1 as int));
        assert(b =~= (seq![e] + b).subrange(1, b.len() + 1 as int));
    }
}


/// A named cursor is a pair of the tree in the sense of `pair_ok`.
pub proof fn names_pair_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires loose(t, h), names(t, h, ids, c, q),
    ensures pair_ok(t, h, q.push(c.idx)),
    decreases q.len(),
{
    let p = q.push(c.idx);
    if q.len() > 0 {
        names_in_kid(t, h, ids, c, q);
        let q1 = q.subrange(1, q.len() as int);
        assert(loose(t.kids[q[0] as int], (h - 1) as nat));
        names_pair_ok(t.kids[q[0] as int], (h - 1) as nat, under(ids, q[0]), c, q1);
        assert(p.subrange(1, p.len() as int) =~= q1.push(c.idx));
        assert(t.kids.len() == t.count + 1);
    }
}

/// `Cursor::last` of the left child of an internal pair is the pair
/// `pred_path` names; at a leaf `pred_path` is the pair itself.
proof fn last_path_is_down(t: Tree, g: nat)
    ensures last_path(t, g) =~= down(t, g, true).push((at(t, down(t, g, true)).count - 1) as nat),
    decreases g,
{
    if g > 0 {
        last_path_is_down(t.kids[t.count as int], (g - 1) as nat);
        let d = down(t.kids[t.count as int], (g - 1) as nat, true);
        concat_at(t, t.count, d);
    }
}

proof fn concat_at(t: Tree, e: nat, d: Seq<nat>)
    ensures at(t, seq![e] + d) == at(t.kids[e as int], d),
{
    step(t, 0, e, d);
}

proof fn pred_shape(t: Tree, h: nat, q: Seq<nat>, idx: nat)
    requires npath(t, h, q),
    ensures pred_path(t, h, q.push(idx)) =~= if q.len() < h {
        q.push(idx) + last_path(at(t, q.push(idx)), (h - q.len() - 1) as nat)
    } else { q.push(idx) },
    decreases q.len(),
{
    let p = q.push(idx);
    if q.len() > 0 {
        split1(q);
        let q1 = q.subrange(1, q.len() as int);
        step(t, h, q[0], q1);
        pred_shape(t.kids[q[0] as int], (h - 1) as nat, q1, idx);
        assert(p.subrange(1, p.len() as int) =~= q1.push(idx));
        assert(q.push(idx) =~= seq![q[0]] + q1.push(idx));
        step(t, h, q[0], q1.push(idx));
        if q.len() < h {
            assert(q.push(idx) + last_path(at(t, q.push(idx)), (h - q.len() - 1) as nat)
                =~= seq![q[0]] + (q1.push(idx) + last_path(at(t, q.push(idx)), (h - q.len() - 1) as nat)));
        }
    } else if h > 0 {
        assert(p =~= seq![idx]);
        step(t, h, idx, Seq::empty());
        assert(seq![idx] + Seq::<nat>::empty() =~= seq![idx]);
    }
}

/// `remove_at(c, tracked)` in the model: the pair removed is `c` at a leaf,
/// else its predecessor (`pred_path`); a tracked cursor equal to the
/// predecessor is moved to `c`, whose slot receives the predecessor's pair;
/// then `rem`, then one `shrink_root` step of an emptied internal root.
pub open spec fn rpair(t: Tree, h: nat, q: Seq<nat>, idx: nat) -> Seq<nat> { pred_path(t, h, q.push(idx)) }

pub open spec fn swap_trk(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, q: Seq<nat>, c: Cur, tr: Cur) -> Cur {
    let rp = rpair(t, h, q, c.idx);
    if q.len() < h && tr == (Cur { id: ids(rp.subrange(0, h as int)), idx: rp[h as int], ht: 0 }) { c } else { tr }
}

pub open spec fn drop0() -> spec_fn(Seq<nat>) -> Seq<nat> { |x: Seq<nat>| seq![0nat] + x }

pub open spec fn shrinks(t: Tree, h: nat, q: Seq<nat>, idx: nat) -> bool {
    h > 0 && rem(t, h, rpair(t, h, q, idx)).count == 0
}

pub open spec fn rm_tree(t: Tree, h: nat, q: Seq<nat>, idx: nat) -> Tree {
    rem_root(t, h, rpair(t, h, q, idx)).0
}

pub open spec fn rm_height(t: Tree, h: nat, q: Seq<nat>, idx: nat) -> nat {
    rem_root(t, h, rpair(t, h, q, idx)).1
}

pub open spec fn rm_ids(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, q: Seq<nat>, idx: nat) -> spec_fn(Seq<nat>) -> int {
    let b = rem_back(t, h, rpair(t, h, q, idx));
    if shrinks(t, h, q, idx) { after(ids, compose(b, drop0())) } else { after(ids, b) }
}

pub open spec fn rm_trk(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, q: Seq<nat>, c: Cur, tr: Cur) -> Cur {
    rem_trk(t, h, rpair(t, h, q, c.idx), ids, swap_trk(t, h, ids, q, c, tr))
}

/// The removal keeps the map valid and its addresses distinct, and every
/// tracked cursor other than `c` names a pair afterwards.
pub proof fn remove_at_live(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>, tr: Cur, tq: Seq<nat>)
    requires valid(t, h, true), inj(t, h, ids), names(t, h, ids, c, q), names(t, h, ids, tr, tq), tr != c,
    ensures
        valid(rm_tree(t, h, q, c.idx), rm_height(t, h, q, c.idx), true),
        inj(rm_tree(t, h, q, c.idx), rm_height(t, h, q, c.idx), rm_ids(t, h, ids, q, c.idx)),
        live(rm_tree(t, h, q, c.idx), rm_height(t, h, q, c.idx), rm_ids(t, h, ids, q, c.idx),
            rm_trk(t, h, ids, q, c, tr)),
{
    remove_at_valid(t, h, ids, c, q);
    let rp = rpair(t, h, q, c.idx);
    let tr1 = swap_trk(t, h, ids, q, c, tr);
    let tq1 = if tr1 == c { q } else { tq };
    valid_is_loose(t, h, true);
    names_pair_ok(t, h, ids, c, q);
    pred_path_ok(t, h, true, q.push(c.idx));
    at_loose(t, h, q);
    pred_shape(t, h, q, c.idx);
    assert(rp.len() == h + 1) by { rpath_len(t, h, rp); }
    assert(!(tq1 == rp.subrange(0, h as int) && tr1.idx == rp[h as int])) by {
        if tq1 == rp.subrange(0, h as int) && tr1.idx == rp[h as int] {
            if tr1 == c {
                assert(q.len() < h ==> q.len() != rp.subrange(0, h as int).len());
                assert(q.len() == h ==> rp =~= q.push(c.idx));
            } else {
                assert(tr1 == tr);
                assert(tr.ht == 0 && tr.id == ids(rp.subrange(0, h as int)));
                if q.len() == h {
                    assert(rp =~= q.push(c.idx));
                    assert(rp.subrange(0, h as int) =~= q);
                }
            }
        }
    }
    rem_live(t, h, true, rp, ids, tr1, tq1);
    rem_paths(t, h, true, rp);
    let r = rem(t, h, rp);
    let b = rem_back(t, h, rp);
    inj_after(t, r, h, ids, b);
    let tr2 = rm_trk(t, h, ids, q, c, tr);
    if shrinks(t, h, q, c.idx) {
        rem_props(t, h, true, rp);
        let w = choose|w: Seq<nat>| #[trigger] names(r, h, after(ids, b), tr2, w);
        assert(w.len() > 0);
        names_in_kid(r, h, after(ids, b), tr2, w);
        assert(w[0] == 0);
        let w1 = w.subrange(1, w.len() as int);
        let k = r.kids[0];
        let ids3 = rm_ids(t, h, ids, q, c.idx);
        assert(ids3(w1) == after(ids, b)(seq![0nat] + w1));
        assert(names(k, (h - 1) as nat, ids3, tr2, w1));
        assert forall|a: Seq<nat>, x: Seq<nat>| npath(k, (h - 1) as nat, a) && npath(k, (h - 1) as nat, x)
            && #[trigger] ids3(a) == #[trigger] ids3(x) implies a == x by {
            step(r, h, 0, a);
            step(r, h, 0, x);
            assert(seq![0nat] + a == seq![0nat] + x);
            assert(a =~= (seq![0nat] + a).subrange(1, a.len() + 1 as int));
            assert(x =~= (seq![0nat] + x).subrange(1, x.len() + 1 as int));
        }
    }
}

proof fn rpath_len(t: Tree, h: nat, p: Seq<nat>)
    requires rpath_ok(t, h, p),
    ensures p.len() == h + 1,
{
}

proof fn remove_at_valid(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires valid(t, h, true), names(t, h, ids, c, q),
    ensures valid(rm_tree(t, h, q, c.idx), rm_height(t, h, q, c.idx), true),
{
    valid_is_loose(t, h, true);
    names_pair_ok(t, h, ids, c, q);
    if h == 0 { assert(q.len() == 0); }
    removal_valid(t, h, q.push(c.idx));
}

// `ExtractIf`: the iteration state is a front and a back cursor. Each
// `try_next` takes the front (`State::take(false)`), which advances it by
// `Cursor::next` unless front and back are equal, and on a `true` reply
// removes the taken pair with both cursors tracked.
pub struct Ends { pub front: Option<Cur>, pub back: Option<Cur> }

pub open spec fn path_of(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> Seq<nat> {
    choose|q: Seq<nat>| #[trigger] names(t, h, ids, c, q)
}

pub open spec fn cur_next(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur) -> Option<Cur> {
    match m_next(t, h, path_of(t, h, ids, c), c.idx) {
        Some((q2, j)) => Some(Cur { id: ids(q2), idx: j, ht: (h - q2.len()) as nat }),
        None => None,
    }
}

pub open spec fn take_front(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, st: Ends) -> Ends {
    match st.front {
        Some(c) => if st.front == st.back { Ends { front: None, back: None } }
            else { Ends { front: cur_next(t, h, ids, c), back: st.back } },
        None => st,
    }
}

pub open spec fn state_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, st: Ends) -> bool {
    valid(t, h, true) && inj(t, h, ids)
        && (st.front matches Some(f) ==> live(t, h, ids, f))
        && (st.back matches Some(b) ==> live(t, h, ids, b))
}

pub open spec fn track(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, q: Seq<nat>, c: Cur, o: Option<Cur>) -> Option<Cur> {
    match o { Some(x) => Some(rm_trk(t, h, ids, q, c, x)), None => None }
}

/// One `try_next` step: the taken cursor names a pair (the predicate reads
/// it), the cursors left in the state name other pairs, and after a removal
/// the state names pairs of the new tree.
pub proof fn extract_step(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, st: Ends, c: Cur)
    requires state_ok(t, h, ids, st), st.front == Some(c),
    ensures
        live(t, h, ids, c),
        state_ok(t, h, ids, take_front(t, h, ids, st)),
        take_front(t, h, ids, st).front != Some(c),
        take_front(t, h, ids, st).back != Some(c),
        ({
            let q = path_of(t, h, ids, c);
            let s1 = take_front(t, h, ids, st);
            state_ok(rm_tree(t, h, q, c.idx), rm_height(t, h, q, c.idx), rm_ids(t, h, ids, q, c.idx),
                Ends { front: track(t, h, ids, q, c, s1.front), back: track(t, h, ids, q, c, s1.back) })
        }),
{
    let q = path_of(t, h, ids, c);
    assert(names(t, h, ids, c, q));
    valid_is_loose(t, h, true);
    let s1 = take_front(t, h, ids, st);
    if st.front != st.back {
        next_ok(t, h, q, c.idx);
        match m_next(t, h, q, c.idx) {
            Some((q2, j)) => {
                let f = Cur { id: ids(q2), idx: j, ht: (h - q2.len()) as nat };
                at_loose(t, h, q2);
                assert(names(t, h, ids, f, q2));
                if f == c {
                    assert(q2 == q);
                }
            },
            None => {},
        }
    }
    let t2 = rm_tree(t, h, q, c.idx);
    let h2 = rm_height(t, h, q, c.idx);
    let ids2 = rm_ids(t, h, ids, q, c.idx);
    remove_at_valid(t, h, ids, c, q);
    match s1.front {
        Some(f) => {
            let fq = path_of(t, h, ids, f);
            assert(names(t, h, ids, f, fq));
            remove_at_live(t, h, ids, c, q, f, fq);
        },
        None => {},
    }
    match s1.back {
        Some(b) => {
            let bq = path_of(t, h, ids, b);
            assert(names(t, h, ids, b, bq));
            remove_at_live(t, h, ids, c, q, b, bq);
        },
        None => {},
    }
    if s1.front is None && s1.back is None {
        rm_inj(t, h, ids, c, q);
    }
}

proof fn rm_inj(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires valid(t, h, true), inj(t, h, ids), names(t, h, ids, c, q),
    ensures inj(rm_tree(t, h, q, c.idx), rm_height(t, h, q, c.idx), rm_ids(t, h, ids, q, c.idx)),
{
    let rp = rpair(t, h, q, c.idx);
    valid_is_loose(t, h, true);
    names_pair_ok(t, h, ids, c, q);
    pred_path_ok(t, h, true, q.push(c.idx));
    rem_paths(t, h, true, rp);
    let r = rem(t, h, rp);
    let b = rem_back(t, h, rp);
    inj_after(t, r, h, ids, b);
    if shrinks(t, h, q, c.idx) {
        rem_props(t, h, true, rp);
        let k = r.kids[0];
        let ids3 = rm_ids(t, h, ids, q, c.idx);
        assert forall|a: Seq<nat>, x: Seq<nat>| npath(k, (h - 1) as nat, a) && npath(k, (h - 1) as nat, x)
            && #[trigger] ids3(a) == #[trigger] ids3(x) implies a == x by {
            step(r, h, 0, a);
            step(r, h, 0, x);
            assert(seq![0nat] + a == seq![0nat] + x);
            assert(a =~= (seq![0nat] + a).subrange(1, a.len() + 1 as int));
            assert(x =~= (seq![0nat] + x).subrange(1, x.len() + 1 as int));
        }
    }
}

/// The state that `extract_if` and `try_retain` build: `first_cursor` and
/// `last_cursor` of a valid map.
pub proof fn extract_start(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, par: spec_fn(int) -> Option<(int, nat)>)
    requires valid(t, h, true), linked(t, h, ids, par),
    ensures ({
        let f = down(t, h, false);
        let l = down(t, h, true);
        state_ok(t, h, ids, Ends {
            front: if at(t, f).count == 0 { None } else { Some(Cur { id: ids(f), idx: 0, ht: 0 }) },
            back: if at(t, l).count == 0 { None } else { Some(Cur { id: ids(l), idx: (at(t, l).count - 1) as nat, ht: 0 }) },
        })
    }),
{
    linked_inj(t, h, ids, par);
    valid_is_loose(t, h, true);
    first_last_names(t, h, ids, false);
    first_last_names(t, h, ids, true);
}

proof fn first_last_names(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, last: bool)
    requires loose(t, h),
    ensures ({
        let d = down(t, h, last);
        at(t, d).count > 0 ==> names(t, h, ids, Cur { id: ids(d), idx: if last { (at(t, d).count - 1) as nat } else { 0 }, ht: 0 }, d)
    }),
{
    ends_ok(t, h, last);
}


/// `Cursor::prev`: the last pair of the subtree left of an internal pair,
/// else the previous pair of the leaf, else the first ancestor pair left of a
/// non-first edge.
pub open spec fn m_prev(t: Tree, h: nat, q: Seq<nat>, idx: nat) -> Option<(Seq<nat>, nat)> {
    let g = (h - q.len()) as nat;
    if g > 0 {
        let cq = q.push(idx);
        let leaf = cq + down(at(t, cq), (g - 1) as nat, true);
        if at(t, leaf).count == 0 { None } else { Some((leaf, (at(t, leaf).count - 1) as nat)) }
    } else if idx > 0 {
        Some((q, (idx - 1) as nat))
    } else {
        climb(t, q, true)
    }
}

pub proof fn prev_ok(t: Tree, h: nat, q: Seq<nat>, idx: nat)
    requires loose(t, h), npath(t, h, q), idx < at(t, q).count,
    ensures match m_prev(t, h, q, idx) {
        Some((q2, j)) => npath(t, h, q2) && j < at(t, q2).count,
        None => true,
    },
{
    at_loose(t, h, q);
    let g = (h - q.len()) as nat;
    if g > 0 {
        let cq = q.push(idx);
        push_step(t, h, q, idx);
        at_loose(t, h, cq);
        down_ok(at(t, cq), (g - 1) as nat, true);
        concat_step(t, h, cq, down(at(t, cq), (g - 1) as nat, true));
    } else if idx == 0 {
        climb_ok(t, h, q, true);
    }
}

/// A pair path (`search` found a pair) and an edge path (`search` stopped at
/// a leaf edge) as the node path and the index of the product cursor.
pub proof fn pair_node(t: Tree, h: nat, p: Seq<nat>)
    requires loose(t, h), pair_ok(t, h, p),
    ensures npath(t, h, p.subrange(0, p.len() - 1)),
        p[p.len() - 1] < at(t, p.subrange(0, p.len() - 1)).count,
    decreases h,
{
    if p.len() > 1 {
        let r = p.subrange(1, p.len() as int);
        assert(t.kids.len() == t.count + 1);
        pair_node(t.kids[p[0] as int], (h - 1) as nat, r);
        assert(p.subrange(0, p.len() - 1) =~= seq![p[0]] + r.subrange(0, r.len() - 1));
        step(t, h, p[0], r.subrange(0, r.len() - 1));
    } else {
        assert(p.subrange(0, 0) =~= Seq::<nat>::empty());
    }
}

pub proof fn edge_node(t: Tree, h: nat, p: Seq<nat>)
    requires loose(t, h), path_ok(t, h, p),
    ensures npath(t, h, p.subrange(0, h as int)), p[h as int] <= at(t, p.subrange(0, h as int)).count,
        at(t, p.subrange(0, h as int)).kids.len() == 0,
    decreases h,
{
    if h > 0 {
        let r = p.subrange(1, p.len() as int);
        assert(loose(t.kids[p[0] as int], (h - 1) as nat));
        edge_node(t.kids[p[0] as int], (h - 1) as nat, r);
        assert(p.subrange(0, h as int) =~= seq![p[0]] + r.subrange(0, (h - 1) as int));
        step(t, h, p[0], r.subrange(0, (h - 1) as int));
        assert(r[(h - 1) as int] == p[h as int]);
    } else {
        assert(p.subrange(0, 0) =~= Seq::<nat>::empty());
    }
}

/// `BTreeMap::lower` and `upper` (the bounds of `range_state`) in the model.
pub open spec fn m_lower(t: Tree, h: nat, reply: spec_fn(nat, nat) -> Reply, inclusive: bool) -> Option<(Seq<nat>, nat)> {
    match m_search(t, h, reply) {
        Searched::Pair(p) => {
            let q = p.subrange(0, p.len() - 1);
            let i = p[p.len() - 1];
            if inclusive { Some((q, i)) } else { m_next(t, h, q, i) }
        },
        Searched::Edge(p) => {
            let q = p.subrange(0, h as int);
            let i = p[h as int];
            if i < at(t, q).count { Some((q, i)) } else { climb(t, q, false) }
        },
    }
}

pub open spec fn m_upper(t: Tree, h: nat, reply: spec_fn(nat, nat) -> Reply, inclusive: bool) -> Option<(Seq<nat>, nat)> {
    match m_search(t, h, reply) {
        Searched::Pair(p) => {
            let q = p.subrange(0, p.len() - 1);
            let i = p[p.len() - 1];
            if inclusive { Some((q, i)) } else { m_prev(t, h, q, i) }
        },
        Searched::Edge(p) => {
            let q = p.subrange(0, h as int);
            let i = p[h as int];
            if i > 0 { Some((q, (i - 1) as nat)) } else { climb(t, q, true) }
        },
    }
}

/// Whatever the user's comparison replies, a bound is a pair of the tree.
pub proof fn bounds_ok(t: Tree, h: nat, reply: spec_fn(nat, nat) -> Reply, inclusive: bool)
    requires valid(t, h, true),
    ensures
        match m_lower(t, h, reply, inclusive) { Some((q, j)) => npath(t, h, q) && j < at(t, q).count, None => true },
        match m_upper(t, h, reply, inclusive) { Some((q, j)) => npath(t, h, q) && j < at(t, q).count, None => true },
{
    valid_is_loose(t, h, true);
    search_paths_ok(t, h, true, reply);
    match m_search(t, h, reply) {
        Searched::Pair(p) => {
            pair_node(t, h, p);
            let q = p.subrange(0, p.len() - 1);
            next_ok(t, h, q, p[p.len() - 1]);
            prev_ok(t, h, q, p[p.len() - 1]);
        },
        Searched::Edge(p) => {
            edge_node(t, h, p);
            let q = p.subrange(0, h as int);
            at_loose(t, h, q);
            climb_ok(t, h, q, false);
            climb_ok(t, h, q, true);
        },
    }
}


/// The ends `range_state` gives `extract_if` (and `try_retain` the
/// unbounded ones): each end is `first_cursor`/`last_cursor` or a bound, and
/// a pair of the tree when present; an empty state has none.
pub open spec fn pos_ok(t: Tree, h: nat, o: Option<(Seq<nat>, nat)>) -> bool {
    match o { Some((q, j)) => npath(t, h, q) && j < at(t, q).count, None => true }
}

pub open spec fn as_cur(h: nat, ids: spec_fn(Seq<nat>) -> int, o: Option<(Seq<nat>, nat)>) -> Option<Cur> {
    match o { Some((q, j)) => Some(Cur { id: ids(q), idx: j, ht: (h - q.len()) as nat }), None => None }
}

pub open spec fn m_first(t: Tree, h: nat, last: bool) -> Option<(Seq<nat>, nat)> {
    let d = down(t, h, last);
    if at(t, d).count == 0 { None } else { Some((d, if last { (at(t, d).count - 1) as nat } else { 0 })) }
}

pub proof fn range_start(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, par: spec_fn(int) -> Option<(int, nat)>,
    reply_lo: spec_fn(nat, nat) -> Reply, reply_hi: spec_fn(nat, nat) -> Reply, inc_lo: bool, inc_hi: bool, lo: nat,
    hi: nat, empty: bool)
    requires valid(t, h, true), linked(t, h, ids, par),
    ensures ({
        let f = if lo == 0 { m_first(t, h, false) } else { m_lower(t, h, reply_lo, inc_lo) };
        let b = if hi == 0 { m_first(t, h, true) } else { m_upper(t, h, reply_hi, inc_hi) };
        state_ok(t, h, ids, if empty { Ends { front: None, back: None } }
            else { Ends { front: as_cur(h, ids, f), back: as_cur(h, ids, b) } })
    }),
{
    linked_inj(t, h, ids, par);
    valid_is_loose(t, h, true);
    ends_ok(t, h, false);
    ends_ok(t, h, true);
    bounds_ok(t, h, reply_lo, inc_lo);
    bounds_ok(t, h, reply_hi, inc_hi);
    let f = if lo == 0 { m_first(t, h, false) } else { m_lower(t, h, reply_lo, inc_lo) };
    let b = if hi == 0 { m_first(t, h, true) } else { m_upper(t, h, reply_hi, inc_hi) };
    assert(pos_ok(t, h, f) && pos_ok(t, h, b));
    match f { Some((q, j)) => { at_loose(t, h, q); assert(names(t, h, ids, as_cur(h, ids, f).unwrap(), q)); }, None => {} }
    match b { Some((q, j)) => { at_loose(t, h, q); assert(names(t, h, ids, as_cur(h, ids, b).unwrap(), q)); }, None => {} }
}


/// The parent links the product stores (`node::parent`): the root has none,
/// every other node links to the node one edge up and that edge's index. This
/// is the node condition's `linked` read at every node, with the root's empty
/// parent that ends every parent walk of the projected bodies. Distinct
/// addresses follow from it.
pub open spec fn linked(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, par: spec_fn(int) -> Option<(int, nat)>) -> bool {
    par(ids(Seq::empty())) is None
        && forall|q: Seq<nat>| #[trigger] npath(t, h, q) && q.len() > 0 ==>
            par(ids(q)) == Some((ids(q.subrange(0, q.len() - 1)), q[q.len() - 1]))
}

proof fn linked_eq(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, par: spec_fn(int) -> Option<(int, nat)>,
    a: Seq<nat>, b: Seq<nat>)
    requires linked(t, h, ids, par), npath(t, h, a), npath(t, h, b), ids(a) == ids(b),
    ensures a == b,
    decreases a.len(),
{
    if a.len() == 0 && b.len() == 0 {
        assert(a =~= b);
    } else if a.len() > 0 && b.len() > 0 {
        let pa = a.subrange(0, a.len() - 1);
        let pb = b.subrange(0, b.len() - 1);
        prefix_step(t, h, a);
        prefix_step(t, h, b);
        assert(par(ids(a)) == par(ids(b)));
        linked_eq(t, h, ids, par, pa, pb);
        assert(a =~= pa.push(a[a.len() - 1]));
        assert(b =~= pb.push(b[b.len() - 1]));
    } else if a.len() > 0 {
        assert(par(ids(a)) is Some);
        assert(b =~= Seq::<nat>::empty());
    } else {
        assert(par(ids(b)) is Some);
        assert(a =~= Seq::<nat>::empty());
    }
}

pub proof fn linked_inj(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, par: spec_fn(int) -> Option<(int, nat)>)
    requires linked(t, h, ids, par),
    ensures inj(t, h, ids),
{
    assert forall|a: Seq<nat>, b: Seq<nat>| npath(t, h, a) && npath(t, h, b)
        && #[trigger] ids(a) == #[trigger] ids(b) implies a == b by {
        linked_eq(t, h, ids, par, a, b);
    }
}

}
}

pub mod rank_model {
use vstd::prelude::*;
use super::*;
use super::iter_model::*;
verus! {

// Part F: in-order ranks (iterator group, parts 2 and 3). `off(q)` counts the
// pairs before the subtree at path `q`, `sz(q)` the pairs inside it, and
// `prank(q, i)` is the in-order rank of pair `i` of the node at `q`. A node is
// live for an owning iterator while its subtree meets the ranks not yet
// consumed (`meets`).
pub open spec fn off(t: Tree, h: nat, q: Seq<nat>) -> nat
    decreases q.len(),
{
    if q.len() == 0 { 0 } else {
        kpairs(t.kids, (h - 1) as nat, q[0]) + q[0]
            + off(t.kids[q[0] as int], (h - 1) as nat, q.subrange(1, q.len() as int))
    }
}

pub open spec fn sz(t: Tree, h: nat, q: Seq<nat>) -> nat {
    pairs(at(t, q), (h - q.len()) as nat)
}

pub open spec fn prank(t: Tree, h: nat, q: Seq<nat>, i: nat) -> nat {
    let g = (h - q.len()) as nat;
    off(t, h, q) + if g == 0 { i } else { kpairs(at(t, q).kids, (g - 1) as nat, i + 1) + i }
}

pub open spec fn meets(t: Tree, h: nat, q: Seq<nat>, lo: nat, hi: nat) -> bool {
    off(t, h, q) < hi && lo < off(t, h, q) + sz(t, h, q)
}

proof fn kpairs_mono(s: Seq<Tree>, h: nat, a: nat, b: nat)
    requires a <= b,
    ensures kpairs(s, h, a) <= kpairs(s, h, b),
    decreases b,
{
    if a < b { kpairs_mono(s, h, a, (b - 1) as nat); }
}

proof fn off_push(t: Tree, h: nat, q: Seq<nat>, k: nat)
    requires q.len() < h,
    ensures
        off(t, h, q.push(k)) == off(t, h, q) + kpairs(at(t, q).kids, (h - q.len() - 1) as nat, k) + k,
        at(t, q.push(k)) == at(t, q).kids[k as int],
    decreases q.len(),
{
    push_step(t, h, q, k);
    if q.len() == 0 {
        let e = Seq::<nat>::empty();
        assert(q.push(k).subrange(1, 1) =~= e);
        assert(q =~= e);
        assert(off(t.kids[k as int], (h - 1) as nat, e) == 0);
        assert(at(t, e) == t);
    } else {
        let r = q.subrange(1, q.len() as int);
        assert(q.push(k).subrange(1, (q.len() + 1) as int) =~= r.push(k));
        assert(q.push(k)[0] == q[0]);
        assert(at(t, q) == at(t.kids[q[0] as int], r));
        off_push(t.kids[q[0] as int], (h - 1) as nat, r, k);
    }
}

proof fn kid_span(t: Tree, h: nat, q: Seq<nat>, k: nat)
    requires q.len() < h,
    ensures off(t, h, q.push(k)) + sz(t, h, q.push(k))
        == off(t, h, q) + kpairs(at(t, q).kids, (h - q.len() - 1) as nat, k + 1) + k,
{
    off_push(t, h, q, k);
}

proof fn node_span(t: Tree, h: nat, q: Seq<nat>)
    requires loose(t, h), npath(t, h, q),
    ensures q.len() <= h, loose(at(t, q), (h - q.len()) as nat),
        sz(t, h, q) == if q.len() == h { at(t, q).count } else {
            at(t, q).count + kpairs(at(t, q).kids, (h - q.len() - 1) as nat, at(t, q).count + 1) },
{
    at_loose(t, h, q);
}

/// A pair of a node lies inside the node's subtree.
pub proof fn prank_in(t: Tree, h: nat, q: Seq<nat>, i: nat)
    requires loose(t, h), npath(t, h, q), i < at(t, q).count,
    ensures off(t, h, q) <= prank(t, h, q, i) < off(t, h, q) + sz(t, h, q),
{
    node_span(t, h, q);
    if q.len() < h {
        kpairs_mono(at(t, q).kids, (h - q.len() - 1) as nat, i + 1, at(t, q).count + 1);
    }
}

proof fn child_in(t: Tree, h: nat, q: Seq<nat>, k: nat)
    requires loose(t, h), npath(t, h, q.push(k)),
    ensures npath(t, h, q), q.len() < h, k <= at(t, q).count,
        off(t, h, q) <= off(t, h, q.push(k)),
        off(t, h, q.push(k)) + sz(t, h, q.push(k)) <= off(t, h, q) + sz(t, h, q),
{
    push_step(t, h, q, k);
    node_span(t, h, q);
    off_push(t, h, q, k);
    kid_span(t, h, q, k);
    kpairs_mono(at(t, q).kids, (h - q.len() - 1) as nat, k + 1, at(t, q).count + 1);
}

/// The subtree of a prefix contains the subtree of the path.
pub proof fn prefix_in(t: Tree, h: nat, q: Seq<nat>, n: nat)
    requires loose(t, h), npath(t, h, q), n <= q.len(),
    ensures npath(t, h, q.subrange(0, n as int)),
        off(t, h, q.subrange(0, n as int)) <= off(t, h, q),
        off(t, h, q) + sz(t, h, q) <= off(t, h, q.subrange(0, n as int)) + sz(t, h, q.subrange(0, n as int)),
    decreases q.len() - n,
{
    if n == q.len() {
        assert(q.subrange(0, n as int) =~= q);
    } else {
        let p = q.subrange(0, q.len() - 1);
        prefix_step(t, h, q);
        assert(q =~= p.push(q[q.len() - 1]));
        child_in(t, h, p, q[q.len() - 1]);
        prefix_in(t, h, p, n);
        assert(p.subrange(0, n as int) =~= q.subrange(0, n as int));
    }
}

/// Every subtree lies inside the root's ranks.
pub proof fn whole_in(t: Tree, h: nat, q: Seq<nat>)
    requires loose(t, h), npath(t, h, q),
    ensures off(t, h, q) + sz(t, h, q) <= pairs(t, h),
{
    prefix_in(t, h, q, 0);
    assert(q.subrange(0, 0) =~= Seq::<nat>::empty());
}

/// Every ancestor of a pair contains its rank.
pub proof fn contains(t: Tree, h: nat, q: Seq<nat>, i: nat, n: nat)
    requires loose(t, h), npath(t, h, q), i < at(t, q).count, n <= q.len(),
    ensures npath(t, h, q.subrange(0, n as int)),
        off(t, h, q.subrange(0, n as int)) <= prank(t, h, q, i),
        prank(t, h, q, i) < off(t, h, q.subrange(0, n as int)) + sz(t, h, q.subrange(0, n as int)),
{
    prank_in(t, h, q, i);
    prefix_in(t, h, q, n);
}

/// The parent walk of `next` ends at the pair whose rank follows the subtree
/// of `q`; the nodes it leaves behind end at that rank too.
pub proof fn climb_front(t: Tree, h: nat, q: Seq<nat>)
    requires loose(t, h), npath(t, h, q),
    ensures match climb(t, q, false) {
        Some((p, i)) => p.len() < q.len() && p == q.subrange(0, p.len() as int) && q[p.len() as int] == i
            && npath(t, h, p) && i < at(t, p).count
            && prank(t, h, p, i) == off(t, h, q) + sz(t, h, q)
            && forall|n: int| p.len() < n <= q.len() ==>
                off(t, h, #[trigger] q.subrange(0, n)) + sz(t, h, q.subrange(0, n)) == off(t, h, q) + sz(t, h, q),
        None => off(t, h, q) + sz(t, h, q) == pairs(t, h)
            && forall|n: int| 0 <= n <= q.len() ==>
                off(t, h, #[trigger] q.subrange(0, n)) + sz(t, h, q.subrange(0, n)) == off(t, h, q) + sz(t, h, q),
    },
    decreases q.len(),
{
    if q.len() == 0 {
        assert(q.subrange(0, 0) =~= q);
        assert(at(t, q) == t);
    } else {
        let p0 = q.subrange(0, q.len() - 1);
        let k = q[q.len() - 1];
        prefix_step(t, h, q);
        assert(q =~= p0.push(k));
        node_span(t, h, p0);
        kid_span(t, h, p0, k);
        assert(q.subrange(0, q.len() as int) =~= q);
        if k < at(t, p0).count {
        } else {
            climb_front(t, h, p0);
            assert forall|n: int| 0 <= n <= p0.len() implies #[trigger] q.subrange(0, n) == p0.subrange(0, n) by {
                assert(q.subrange(0, n) =~= p0.subrange(0, n));
            }
            match climb(t, p0, false) {
                Some((p, i)) => { assert(p0.subrange(0, p.len() as int) =~= q.subrange(0, p.len() as int)); },
                None => {},
            }
        }
    }
}

/// The parent walk of `prev` ends at the pair whose rank precedes the subtree
/// of `q`; the nodes it leaves behind start at the subtree's first rank.
pub proof fn climb_back(t: Tree, h: nat, q: Seq<nat>)
    requires loose(t, h), npath(t, h, q),
    ensures match climb(t, q, true) {
        Some((p, i)) => p.len() < q.len() && p == q.subrange(0, p.len() as int) && q[p.len() as int] == i + 1
            && npath(t, h, p) && i < at(t, p).count
            && prank(t, h, p, i) + 1 == off(t, h, q)
            && forall|n: int| p.len() < n <= q.len() ==> off(t, h, #[trigger] q.subrange(0, n)) == off(t, h, q),
        None => off(t, h, q) == 0
            && forall|n: int| 0 <= n <= q.len() ==> off(t, h, #[trigger] q.subrange(0, n)) == 0,
    },
    decreases q.len(),
{
    if q.len() == 0 {
        assert(q.subrange(0, 0) =~= q);
    } else {
        let p0 = q.subrange(0, q.len() - 1);
        let k = q[q.len() - 1];
        prefix_step(t, h, q);
        assert(q =~= p0.push(k));
        node_span(t, h, p0);
        off_push(t, h, p0, k);
        assert(q.subrange(0, q.len() as int) =~= q);
        if k > 0 {
            assert(kpairs(at(t, p0).kids, (h - p0.len() - 1) as nat, ((k - 1) + 1) as nat)
                == kpairs(at(t, p0).kids, (h - p0.len() - 1) as nat, k));
        } else {
            climb_back(t, h, p0);
            assert forall|n: int| 0 <= n <= p0.len() implies #[trigger] q.subrange(0, n) == p0.subrange(0, n) by {
                assert(q.subrange(0, n) =~= p0.subrange(0, n));
            }
            match climb(t, p0, true) {
                Some((p, i)) => { assert(p0.subrange(0, p.len() as int) =~= q.subrange(0, p.len() as int)); },
                None => {},
            }
        }
    }
}

/// The descent of `first` (`last == false`) keeps the first rank of the
/// subtree; that of `last` keeps its end.
pub proof fn down_rank(t: Tree, h: nat, q: Seq<nat>, last: bool)
    requires loose(t, h), npath(t, h, q),
    ensures ({
        let d = q + down(at(t, q), (h - q.len()) as nat, last);
        &&& npath(t, h, d) && d.len() == h && q == d.subrange(0, q.len() as int)
        &&& forall|n: int| q.len() <= n <= h ==> if last {
                off(t, h, #[trigger] d.subrange(0, n)) + sz(t, h, d.subrange(0, n)) == off(t, h, q) + sz(t, h, q)
            } else { off(t, h, d.subrange(0, n)) == off(t, h, q) }
    }),
    decreases h - q.len(),
{
    node_span(t, h, q);
    let g = (h - q.len()) as nat;
    let d = q + down(at(t, q), g, last);
    if g == 0 {
        assert(d =~= q);
        assert(d.subrange(0, q.len() as int) =~= q);
    } else {
        let e: nat = if last { at(t, q).count } else { 0 };
        let q1 = q.push(e);
        push_step(t, h, q, e);
        off_push(t, h, q, e);
        kid_span(t, h, q, e);
        down_rank(t, h, q1, last);
        assert(down(at(t, q), g, last) == seq![e] + down(at(t, q).kids[e as int], (g - 1) as nat, last));
        assert(d =~= q1 + down(at(t, q1), (h - q1.len()) as nat, last));
        assert(d.subrange(0, q.len() as int) =~= q);
        assert(d.subrange(0, q1.len() as int) =~= q1);
    }
}

proof fn at_valid(t: Tree, h: nat, root: bool, q: Seq<nat>)
    requires valid(t, h, root), npath(t, h, q), q.len() > 0,
    ensures valid(at(t, q), (h - q.len()) as nat, false),
    decreases q.len(),
{
    let s = q.subrange(1, q.len() as int);
    assert(q =~= seq![q[0]] + s);
    step(t, h, q[0], s);
    if s.len() > 0 { at_valid(t.kids[q[0] as int], (h - 1) as nat, false, s); }
}

proof fn pairs_count(t: Tree, h: nat)
    ensures pairs(t, h) >= t.count,
{
}

/// Below the root every node of a valid tree has pairs.
pub proof fn sz_pos(t: Tree, h: nat, q: Seq<nat>)
    requires valid(t, h, true), npath(t, h, q), q.len() > 0,
    ensures sz(t, h, q) >= 5, at(t, q).count >= 5,
{
    at_valid(t, h, true, q);
    pairs_count(at(t, q), (h - q.len()) as nat);
}

/// `State::advance_owned` (front, `remaining` stays above zero): the next
/// front is the pair of the following rank. In the parent-walk case the nodes
/// it retires (the prefixes of the old path below the new pair) end at the
/// taken pair, so no later rank lies in them.
pub proof fn own_front(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat)
    requires valid(t, h, true), npath(t, h, qf), i < at(t, qf).count, npath(t, h, qb), j < at(t, qb).count,
        prank(t, h, qf, i) < prank(t, h, qb, j),
    ensures match m_next(t, h, qf, i) {
        Some((q2, i2)) => npath(t, h, q2) && i2 < at(t, q2).count && prank(t, h, q2, i2) == prank(t, h, qf, i) + 1
            && (q2.len() < qf.len() ==> q2 == qf.subrange(0, q2.len() as int)
                && forall|n: int| q2.len() < n <= qf.len() ==>
                    off(t, h, #[trigger] qf.subrange(0, n)) + sz(t, h, qf.subrange(0, n)) == prank(t, h, qf, i) + 1)
            && (q2.len() >= qf.len() ==> qf == q2.subrange(0, qf.len() as int)),
        None => false,
    },
{
    valid_is_loose(t, h, true);
    node_span(t, h, qf);
    let g = (h - qf.len()) as nat;
    if g > 0 {
        let cq = qf.push(i + 1);
        push_step(t, h, qf, i + 1);
        off_push(t, h, qf, i + 1);
        down_rank(t, h, cq, false);
        let d = cq + down(at(t, cq), (g - 1) as nat, false);
        assert(d.subrange(0, d.len() as int) =~= d);
        sz_pos(t, h, d);
        assert(d.subrange(0, qf.len() as int) =~= qf) by {
            assert(d.subrange(0, qf.len() as int) =~= cq.subrange(0, qf.len() as int));
        }
    } else if i + 1 < at(t, qf).count {
        assert(qf.subrange(0, qf.len() as int) =~= qf);
    } else {
        climb_front(t, h, qf);
        prank_in(t, h, qb, j);
        whole_in(t, h, qb);
    }
}

/// `State::advance_owned` (back): the mirror of `own_front`.
pub proof fn own_back(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat)
    requires valid(t, h, true), npath(t, h, qf), i < at(t, qf).count, npath(t, h, qb), j < at(t, qb).count,
        prank(t, h, qf, i) < prank(t, h, qb, j),
    ensures match m_prev(t, h, qb, j) {
        Some((q2, j2)) => npath(t, h, q2) && j2 < at(t, q2).count && prank(t, h, q2, j2) + 1 == prank(t, h, qb, j)
            && (q2.len() < qb.len() ==> q2 == qb.subrange(0, q2.len() as int)
                && forall|n: int| q2.len() < n <= qb.len() ==>
                    off(t, h, #[trigger] qb.subrange(0, n)) == prank(t, h, qb, j))
            && (q2.len() >= qb.len() ==> qb == q2.subrange(0, qb.len() as int)),
        None => false,
    },
{
    valid_is_loose(t, h, true);
    node_span(t, h, qb);
    let g = (h - qb.len()) as nat;
    if g > 0 {
        let cq = qb.push(j);
        push_step(t, h, qb, j);
        kid_span(t, h, qb, j);
        down_rank(t, h, cq, true);
        let d = cq + down(at(t, cq), (g - 1) as nat, true);
        assert(d.subrange(0, d.len() as int) =~= d);
        sz_pos(t, h, d);
        assert(d.subrange(0, qb.len() as int) =~= qb) by {
            assert(d.subrange(0, qb.len() as int) =~= cq.subrange(0, qb.len() as int));
        }
    } else if j > 0 {
        assert(qb.subrange(0, qb.len() as int) =~= qb);
    } else {
        climb_back(t, h, qb);
        prank_in(t, h, qf, i);
    }
}

/// `State::new` (`first_cursor`, `last_cursor`, `len`): the front is rank 0
/// and the back the last rank, or the tree has no pair.
pub proof fn own_start(t: Tree, h: nat)
    requires valid(t, h, true),
    ensures ({
        let f = down(t, h, false);
        let b = down(t, h, true);
        &&& npath(t, h, f) && npath(t, h, b) && f.len() == h && b.len() == h
        &&& (at(t, f).count == 0 <==> pairs(t, h) == 0)
        &&& (at(t, b).count == 0 <==> pairs(t, h) == 0)
        &&& at(t, f).count > 0 ==> prank(t, h, f, 0) == 0
        &&& at(t, b).count > 0 ==> prank(t, h, b, (at(t, b).count - 1) as nat) + 1 == pairs(t, h)
    }),
{
    valid_is_loose(t, h, true);
    let e = Seq::<nat>::empty();
    assert(at(t, e) == t);
    assert(e + down(t, h, false) =~= down(t, h, false));
    assert(e + down(t, h, true) =~= down(t, h, true));
    down_rank(t, h, e, false);
    down_rank(t, h, e, true);
    let f = down(t, h, false);
    let b = down(t, h, true);
    assert(f.subrange(0, h as int) =~= f);
    assert(b.subrange(0, h as int) =~= b);
    if h > 0 {
        sz_pos(t, h, f);
        sz_pos(t, h, b);
        pairs_count(t, h);
    } else {
        assert(f =~= e);
        assert(b =~= e);
    }
}

// `BorrowState`: an edge is a node path and an index. At a leaf it is an
// edge (`i <= count`); above, one pending pair (`i < count`). The front edge
// stands before rank `fpos`, the back edge after rank `epos - 1`.
pub open spec fn edge_ok(t: Tree, h: nat, q: Seq<nat>, i: nat) -> bool {
    npath(t, h, q) && if q.len() == h { i <= at(t, q).count } else { i < at(t, q).count }
}

pub open spec fn fpos(t: Tree, h: nat, q: Seq<nat>, i: nat) -> nat {
    if q.len() == h { off(t, h, q) + i } else { prank(t, h, q, i) }
}

pub open spec fn epos(t: Tree, h: nat, q: Seq<nat>, i: nat) -> nat {
    if q.len() == h { off(t, h, q) + i } else { prank(t, h, q, i) + 1 }
}

/// `BorrowState::edge`: the leaf edge reached from the node at `q`.
pub open spec fn bedge(t: Tree, h: nat, q: Seq<nat>, back: bool) -> (Seq<nat>, nat) {
    let d = q + down(at(t, q), (h - q.len()) as nat, back);
    (d, if back { at(t, d).count } else { 0 })
}

/// `BorrowState::take` on the pinned body: the taken pair and the new edge,
/// or `None` where the parent walk reaches the root.
pub open spec fn btake(t: Tree, h: nat, q: Seq<nat>, i: nat, last: bool, back: bool)
    -> Option<((Seq<nat>, nat), (Seq<nat>, nat))>
{
    if q.len() < h {
        Some(((q, i), if last { (q, i) } else { bedge(t, h, q.push(if back { i } else { i + 1 }), back) }))
    } else if back && i > 0 {
        Some(((q, (i - 1) as nat), (q, (i - 1) as nat)))
    } else if !back && i < at(t, q).count {
        Some(((q, i), (q, i + 1)))
    } else {
        match climb(t, q, back) {
            None => None,
            Some((p, k)) => Some(((p, k), if last { (p, k) } else {
                bedge(t, h, p.push(if back { k } else { k + 1 }), back) })),
        }
    }
}

proof fn bedge_ok(t: Tree, h: nat, q: Seq<nat>, back: bool)
    requires valid(t, h, true), npath(t, h, q), q.len() > 0,
    ensures ({
        let (d, k) = bedge(t, h, q, back);
        &&& edge_ok(t, h, d, k) && d.len() == h && q == d.subrange(0, q.len() as int)
        &&& if back { off(t, h, d) + k == off(t, h, q) + sz(t, h, q) } else { off(t, h, d) + k == off(t, h, q) }
        &&& forall|n: int| q.len() <= n <= h ==> off(t, h, #[trigger] d.subrange(0, n)) <= off(t, h, d)
            && off(t, h, d) < off(t, h, d.subrange(0, n)) + sz(t, h, d.subrange(0, n))
    }),
{
    valid_is_loose(t, h, true);
    down_rank(t, h, q, back);
    let d = q + down(at(t, q), (h - q.len()) as nat, back);
    assert(d.subrange(0, h as int) =~= d);
    sz_pos(t, h, d);
    node_span(t, h, d);
    assert forall|n: int| q.len() <= n <= h implies off(t, h, #[trigger] d.subrange(0, n)) <= off(t, h, d)
        && off(t, h, d) < off(t, h, d.subrange(0, n)) + sz(t, h, d.subrange(0, n)) by {
        prefix_in(t, h, d, n as nat);
    }
}

/// What one exact `take` gives (see `bor_step`).
pub open spec fn bor_post(t: Tree, h: nat, q: Seq<nat>, i: nat, back: bool, f: nat, e: nat, lo: nat, hi: nat) -> bool {
    let last = e - f == 1;
    let x: nat = if back { (e - 1) as nat } else { f };
    match btake(t, h, q, i, last, back) {
        None => false,
        Some(((cq, ci), (nq, ni))) => {
            &&& npath(t, h, cq) && ci < at(t, cq).count && prank(t, h, cq, ci) == x
            &&& cq == q.subrange(0, cq.len() as int)
            &&& forall|n: int| 0 <= n <= q.len() ==> meets(t, h, #[trigger] q.subrange(0, n), lo, hi)
            &&& !last ==> edge_ok(t, h, nq, ni) && meets(t, h, nq, lo, hi)
                && (if back { epos(t, h, nq, ni) == e - 1 } else { fpos(t, h, nq, ni) == f + 1 })
                && forall|n: int| 0 <= n <= nq.len() ==> meets(t, h, #[trigger] nq.subrange(0, n), lo, hi)
        },
    }
}

pub open spec fn bor_pre(t: Tree, h: nat, q: Seq<nat>, i: nat, back: bool, f: nat, e: nat, lo: nat, hi: nat) -> bool {
    valid(t, h, true) && edge_ok(t, h, q, i) && lo <= f && f < e && e <= hi && hi <= pairs(t, h)
        && (if back { e == epos(t, h, q, i) } else { f == fpos(t, h, q, i) })
        && meets(t, h, q, lo, hi)
}

proof fn up_meets(t: Tree, h: nat, q: Seq<nat>, lo: nat, hi: nat)
    requires loose(t, h), npath(t, h, q), meets(t, h, q, lo, hi),
    ensures forall|n: int| 0 <= n <= q.len() ==> meets(t, h, #[trigger] q.subrange(0, n), lo, hi),
{
    assert forall|n: int| 0 <= n <= q.len() implies meets(t, h, #[trigger] q.subrange(0, n), lo, hi) by {
        prefix_in(t, h, q, n as nat);
    }
}

/// The descent below pair `k` of the node at `p` (a prefix of `q`) to the
/// edge at rank position `y`: every node on the new path meets `[lo, hi)`.
proof fn descend_meets(t: Tree, h: nat, p: Seq<nat>, k: nat, kk: nat, back: bool, y: nat, lo: nat, hi: nat)
    requires valid(t, h, true), npath(t, h, p), p.len() < h, k < at(t, p).count, lo <= y, y < hi,
        kk == if back { k } else { k + 1 },
        y as int == if back { prank(t, h, p, k) - 1 } else { prank(t, h, p, k) + 1int },
        forall|n: int| 0 <= n <= p.len() ==> meets(t, h, #[trigger] p.subrange(0, n), lo, hi),
    ensures ({
        let (d, dk) = bedge(t, h, p.push(kk), back);
        &&& edge_ok(t, h, d, dk) && meets(t, h, d, lo, hi)
        &&& (if back { epos(t, h, d, dk) == y + 1 } else { fpos(t, h, d, dk) == y })
        &&& forall|n: int| 0 <= n <= d.len() ==> meets(t, h, #[trigger] d.subrange(0, n), lo, hi)
    }),
{
    valid_is_loose(t, h, true);
    node_span(t, h, p);
    let cq = p.push(kk);
    push_step(t, h, p, kk);
    off_push(t, h, p, kk);
    kid_span(t, h, p, kk);
    bedge_ok(t, h, cq, back);
    let (d, dk) = bedge(t, h, cq, back);
    sz_pos(t, h, d);
    assert(d.subrange(0, d.len() as int) =~= d);
    assert forall|n: int| 0 <= n <= d.len() implies meets(t, h, #[trigger] d.subrange(0, n), lo, hi) by {
        prefix_in(t, h, d, n as nat);
        if n < cq.len() {
            assert(d.subrange(0, n) =~= p.subrange(0, n)) by {
                assert(d.subrange(0, n) =~= cq.subrange(0, n));
            }
        }
    }
}

proof fn bor_internal(t: Tree, h: nat, q: Seq<nat>, i: nat, back: bool, f: nat, e: nat, lo: nat, hi: nat)
    requires bor_pre(t, h, q, i, back, f, e, lo, hi), q.len() < h,
    ensures bor_post(t, h, q, i, back, f, e, lo, hi),
{
    valid_is_loose(t, h, true);
    up_meets(t, h, q, lo, hi);
    assert(q.subrange(0, q.len() as int) =~= q);
    prank_in(t, h, q, i);
    let last = e - f == 1;
    let x: nat = if back { (e - 1) as nat } else { f };
    assert(prank(t, h, q, i) == x);
    if !last {
        let k: nat = if back { i } else { i + 1 };
        descend_meets(t, h, q, i, if back { i } else { i + 1 }, back, if back { (e - 2) as nat } else { f + 1 }, lo, hi);
        let (d, dk) = bedge(t, h, q.push(k), back);
        assert(btake(t, h, q, i, last, back) == Some(((q, i), (d, dk))));
        assert(edge_ok(t, h, d, dk));
        assert(if back { epos(t, h, d, dk) == e - 1 } else { fpos(t, h, d, dk) == f + 1 });
        assert(meets(t, h, d, lo, hi));
        assert(forall|n: int| 0 <= n <= d.len() ==> meets(t, h, #[trigger] d.subrange(0, n), lo, hi));
        assert(forall|n: int| 0 <= n <= q.len() ==> meets(t, h, #[trigger] q.subrange(0, n), lo, hi));
        assert(npath(t, h, q) && i < at(t, q).count);
        assert(q == q.subrange(0, q.len() as int));
    } else {
        assert(btake(t, h, q, i, last, back) == Some(((q, i), (q, i))));
    }
}

proof fn bor_leaf(t: Tree, h: nat, q: Seq<nat>, i: nat, back: bool, f: nat, e: nat, lo: nat, hi: nat)
    requires bor_pre(t, h, q, i, back, f, e, lo, hi), q.len() == h,
        (back && i > 0) || (!back && i < at(t, q).count),
    ensures bor_post(t, h, q, i, back, f, e, lo, hi),
{
    valid_is_loose(t, h, true);
    up_meets(t, h, q, lo, hi);
    assert(q.subrange(0, q.len() as int) =~= q);
}

proof fn bor_climb(t: Tree, h: nat, q: Seq<nat>, i: nat, back: bool, f: nat, e: nat, lo: nat, hi: nat)
    requires bor_pre(t, h, q, i, back, f, e, lo, hi), q.len() == h,
        !((back && i > 0) || (!back && i < at(t, q).count)),
    ensures bor_post(t, h, q, i, back, f, e, lo, hi),
{
    valid_is_loose(t, h, true);
    node_span(t, h, q);
    up_meets(t, h, q, lo, hi);
    whole_in(t, h, q);
    if back { climb_back(t, h, q); } else { climb_front(t, h, q); }
    match climb(t, q, back) {
        None => {},
        Some((p, k)) => {
            prank_in(t, h, p, k);
            assert forall|n: int| 0 <= n <= p.len() implies meets(t, h, #[trigger] p.subrange(0, n), lo, hi) by {
                assert(p.subrange(0, n) =~= q.subrange(0, n));
            }
            let last = e - f == 1;
            let x: nat = if back { (e - 1) as nat } else { f };
            assert(prank(t, h, p, k) == x);
            if !last {
                let kk: nat = if back { k } else { k + 1 };
                descend_meets(t, h, p, k, kk, back, if back { (e - 2) as nat } else { f + 1 }, lo, hi);
                let (d, dk) = bedge(t, h, p.push(kk), back);
                assert(btake(t, h, q, i, last, back) == Some(((p, k), (d, dk))));
            } else {
                assert(btake(t, h, q, i, last, back) == Some(((p, k), (p, k))));
            }
        },
    }
}

/// One exact `take` (`Iter`, `IterMut`, `Keys`, `Values`, `as_iter`): with
/// `rem = epos(back) - fpos(front) > 0` and the moved edge's node meeting the
/// live ranks `[lo, hi)`, the taken pair has the rank at the moved end, the
/// parent walk does not reach the root, every node read meets `[lo, hi)`,
/// and the new edge is an edge at the next position whose nodes meet
/// `[lo, hi)`. The last pair (`rem == 1`) is taken without a descent.
pub proof fn bor_step(t: Tree, h: nat, q: Seq<nat>, i: nat, back: bool, f: nat, e: nat, lo: nat, hi: nat)
    requires bor_pre(t, h, q, i, back, f, e, lo, hi),
    ensures bor_post(t, h, q, i, back, f, e, lo, hi),
{
    valid_is_loose(t, h, true);
    node_span(t, h, q);
    if q.len() < h { bor_internal(t, h, q, i, back, f, e, lo, hi); }
    else if (back && i > 0) || (!back && i < at(t, q).count) { bor_leaf(t, h, q, i, back, f, e, lo, hi); }
    else { bor_climb(t, h, q, i, back, f, e, lo, hi); }
}

/// `BorrowState::new(map)`: both edges of the whole tree, positions 0 and
/// `pairs`, both nodes meeting `[0, pairs)` when the tree has a pair.
pub proof fn bor_new(t: Tree, h: nat)
    requires valid(t, h, true),
    ensures ({
        let e = Seq::<nat>::empty();
        let (fq, fi) = bedge(t, h, e, false);
        let (bq, bi) = bedge(t, h, e, true);
        &&& edge_ok(t, h, fq, fi) && edge_ok(t, h, bq, bi)
        &&& fpos(t, h, fq, fi) == 0 && epos(t, h, bq, bi) == pairs(t, h)
        &&& pairs(t, h) > 0 ==> meets(t, h, fq, 0, pairs(t, h)) && meets(t, h, bq, 0, pairs(t, h))
    }),
{
    valid_is_loose(t, h, true);
    let e = Seq::<nat>::empty();
    assert(at(t, e) == t);
    down_rank(t, h, e, false);
    down_rank(t, h, e, true);
    let fq = e + down(t, h, false);
    let bq = e + down(t, h, true);
    assert(fq.subrange(0, h as int) =~= fq);
    assert(bq.subrange(0, h as int) =~= bq);
    node_span(t, h, fq);
    node_span(t, h, bq);
    if h > 0 {
        sz_pos(t, h, fq);
        sz_pos(t, h, bq);
    } else {
        assert(fq =~= e);
        assert(bq =~= e);
    }
}

/// `BorrowState::remaining` of an owning state (`IntoIter::as_iter`, and the
/// one-pair state of `ExtractIf`'s `Debug`): front pair at rank `a`, back pair
/// at rank `b >= a`. The edges stand at positions `a` and `b + 1`, so the
/// exact count `b - a + 1` is `epos - fpos`, and both nodes meet `[a, b + 1)`.
pub proof fn bor_from_owned(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat)
    requires valid(t, h, true), npath(t, h, qf), i < at(t, qf).count, npath(t, h, qb), j < at(t, qb).count,
        prank(t, h, qf, i) <= prank(t, h, qb, j),
    ensures ({
        let bj: nat = if qb.len() == h { j + 1 } else { j };
        let a = prank(t, h, qf, i);
        let b = prank(t, h, qb, j);
        &&& edge_ok(t, h, qf, i) && edge_ok(t, h, qb, bj)
        &&& fpos(t, h, qf, i) == a && epos(t, h, qb, bj) == b + 1 && b + 1 <= pairs(t, h)
        &&& meets(t, h, qf, a, b + 1) && meets(t, h, qb, a, b + 1)
    }),
{
    valid_is_loose(t, h, true);
    node_span(t, h, qf);
    node_span(t, h, qb);
    prank_in(t, h, qf, i);
    prank_in(t, h, qb, j);
    whole_in(t, h, qb);
}

/// A take of a range (`Range`, `RangeMut`; not exact): every node of the
/// borrowed map is live, and an edge gives either `None` or a pair and a new
/// edge.
pub proof fn bor_any_step(t: Tree, h: nat, q: Seq<nat>, i: nat, back: bool)
    requires valid(t, h, true), edge_ok(t, h, q, i),
    ensures match btake(t, h, q, i, false, back) {
        None => true,
        Some(((cq, ci), (nq, ni))) => npath(t, h, cq) && ci < at(t, cq).count && edge_ok(t, h, nq, ni),
    },
{
    valid_is_loose(t, h, true);
    node_span(t, h, q);
    if q.len() < h {
        let k: nat = if back { i } else { i + 1 };
        push_step(t, h, q, k);
        bedge_ok(t, h, q.push(k), back);
    } else if (back && i > 0) || (!back && i < at(t, q).count) {
    } else {
        climb_ok(t, h, q, back);
        match climb(t, q, back) {
            None => {},
            Some((p, k)) => {
                node_span(t, h, p);
                let kk: nat = if back { k } else { k + 1 };
                push_step(t, h, p, kk);
                bedge_ok(t, h, p.push(kk), back);
            },
        }
    }
}

/// `BorrowState::interval` of a range state (pairs from `range_state`):
/// internal pairs become the adjacent leaf edges, leaf back pairs the edge
/// after them; all are edges of the tree.
pub proof fn bor_interval(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat)
    requires valid(t, h, true), npath(t, h, qf), i < at(t, qf).count, npath(t, h, qb), j < at(t, qb).count,
    ensures
        if qf.len() < h { edge_ok(t, h, bedge(t, h, qf.push(i), true).0, bedge(t, h, qf.push(i), true).1) }
        else { edge_ok(t, h, qf, i) },
        if qb.len() < h { edge_ok(t, h, bedge(t, h, qb.push(j + 1), false).0, bedge(t, h, qb.push(j + 1), false).1) }
        else { edge_ok(t, h, qb, j + 1) },
{
    valid_is_loose(t, h, true);
    node_span(t, h, qf);
    node_span(t, h, qb);
    if qf.len() < h { push_step(t, h, qf, i); bedge_ok(t, h, qf.push(i), true); }
    if qb.len() < h { push_step(t, h, qb, j + 1); bedge_ok(t, h, qb.push(j + 1), false); }
}

/// `IntoIter::drop_next` without destructors: the skip of `drop_skip` keeps
/// the front a pair of the same leaf, at rank `a + skip <= b`.
pub proof fn own_skip(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat, skip: nat)
    requires valid(t, h, true), npath(t, h, qf), qf.len() == h, i < at(t, qf).count,
        npath(t, h, qb), j < at(t, qb).count, prank(t, h, qf, i) <= prank(t, h, qb, j),
        skip == if at(t, qf).count - i - 1 <= prank(t, h, qb, j) - prank(t, h, qf, i) {
            at(t, qf).count - i - 1 } else { prank(t, h, qb, j) - prank(t, h, qf, i) },
    ensures at(t, qf).count <= 11, i + skip < at(t, qf).count,
        prank(t, h, qf, i + skip) == prank(t, h, qf, i) + skip,
        prank(t, h, qf, i + skip) <= prank(t, h, qb, j),
{
    valid_is_loose(t, h, true);
    node_span(t, h, qf);
}

/// The last pair of an owning iterator: every node the final parent walk
/// retires is a prefix of the pair's path and contains its rank.
pub proof fn own_last(t: Tree, h: nat, q: Seq<nat>, i: nat)
    requires valid(t, h, true), npath(t, h, q), i < at(t, q).count,
    ensures forall|n: int| 0 <= n <= q.len() ==> meets(t, h, #[trigger] q.subrange(0, n),
        prank(t, h, q, i), prank(t, h, q, i) + 1),
{
    valid_is_loose(t, h, true);
    assert forall|n: int| 0 <= n <= q.len() implies meets(t, h, #[trigger] q.subrange(0, n),
        prank(t, h, q, i), prank(t, h, q, i) + 1) by {
        contains(t, h, q, i, n as nat);
    }
}

/// A product edge `(node, index, height)` names the path of its node; with
/// distinct addresses (`inj`) the path is unique.
pub open spec fn enames(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>) -> bool {
    edge_ok(t, h, q, c.idx) && ids(q) == c.id && c.ht + q.len() == h
}

pub proof fn enames_unique(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, a: Seq<nat>, b: Seq<nat>)
    requires inj(t, h, ids), enames(t, h, ids, c, a), enames(t, h, ids, c, b),
    ensures a == b,
{
}

/// The exact borrowed state: edges at positions `f` and `e`, `rem == e - f`,
/// inside the live ranks `[lo, hi)`, and (while `rem > 0`) both edge nodes
/// meeting `[lo, hi)`.
pub open spec fn bor_inv(t: Tree, h: nat, fq: Seq<nat>, fi: nat, bq: Seq<nat>, bi: nat, rem: nat, lo: nat, hi: nat) -> bool {
    valid(t, h, true) && hi <= pairs(t, h)
        && (rem > 0 ==> edge_ok(t, h, fq, fi) && edge_ok(t, h, bq, bi)
            && lo <= fpos(t, h, fq, fi) && epos(t, h, bq, bi) <= hi
            && fpos(t, h, fq, fi) + rem == epos(t, h, bq, bi)
            && meets(t, h, fq, lo, hi) && meets(t, h, bq, lo, hi))
}

/// One exact take keeps the invariant with `rem - 1` (the taken pair meets
/// `[lo, hi)`; see `bor_step` for the nodes read).
pub proof fn bor_inv_step(t: Tree, h: nat, fq: Seq<nat>, fi: nat, bq: Seq<nat>, bi: nat, rem: nat, lo: nat, hi: nat, back: bool)
    requires bor_inv(t, h, fq, fi, bq, bi, rem, lo, hi), rem > 0,
    ensures ({
        let (q, i) = if back { (bq, bi) } else { (fq, fi) };
        match btake(t, h, q, i, rem == 1, back) {
            None => false,
            Some(((cq, ci), (nq, ni))) => npath(t, h, cq) && ci < at(t, cq).count
                && prank(t, h, cq, ci) >= lo && prank(t, h, cq, ci) < hi
                && if back { bor_inv(t, h, fq, fi, nq, ni, (rem - 1) as nat, lo, hi) }
                   else { bor_inv(t, h, nq, ni, bq, bi, (rem - 1) as nat, lo, hi) },
        }
    }),
{
    let f = fpos(t, h, fq, fi);
    let e = epos(t, h, bq, bi);
    if back { bor_step(t, h, bq, bi, true, f, e, lo, hi); } else { bor_step(t, h, fq, fi, false, f, e, lo, hi); }
}

/// The owning state (`IntoIter`, `PlanningStream`): front pair at rank `a`,
/// back pair at rank `b`, `rem == b - a + 1`.
pub open spec fn own_inv(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat, rem: nat) -> bool {
    valid(t, h, true)
        && (rem > 0 ==> npath(t, h, qf) && i < at(t, qf).count && npath(t, h, qb) && j < at(t, qb).count
            && prank(t, h, qf, i) + rem == prank(t, h, qb, j) + 1)
}

/// `advance_owned` keeps the owning invariant with `rem - 1`.
pub proof fn own_inv_step(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat, rem: nat, back: bool)
    requires own_inv(t, h, qf, i, qb, j, rem), rem > 1,
    ensures if back {
            match m_prev(t, h, qb, j) { Some((q2, j2)) => own_inv(t, h, qf, i, q2, j2, (rem - 1) as nat), None => false }
        } else {
            match m_next(t, h, qf, i) { Some((q2, i2)) => own_inv(t, h, q2, i2, qb, j, (rem - 1) as nat), None => false }
        },
{
    if back { own_back(t, h, qf, i, qb, j); } else { own_front(t, h, qf, i, qb, j); }
}


/// `BorrowState::empty` (and an exhausted state): with `rem == 0` the
/// invariant holds for any edges, so the dangling edges are never followed.
/// `BorrowState::clone` copies the three words and keeps it as is.
pub proof fn bor_empty(t: Tree, h: nat, fq: Seq<nat>, fi: nat, bq: Seq<nat>, bi: nat, lo: nat, hi: nat)
    requires valid(t, h, true), hi <= pairs(t, h),
    ensures bor_inv(t, h, fq, fi, bq, bi, 0, lo, hi),
{
}

}
}

/// Part G: the cursor literals of `btree_cursor_literals` (coordinator acceptance of
/// 2026-12-18). Each literal stores cursors another projected body produced, a copy of a
/// state's cursors, or none; the map literals store the words of a map without a root.
pub mod literal_model {
use vstd::prelude::*;
use super::*;
use super::iter_model::*;
use super::rank_model::*;
verus! {

/// A cursor that names a pair of a valid tree has the words of the contract:
/// its index is below the node count (at most 11) and its height at most the tree's.
pub proof fn cur_words(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires valid(t, h, true), names(t, h, ids, c, q),
    ensures c.idx < 11, c.ht <= h,
{
    valid_is_loose(t, h, true);
    at_loose(t, h, q);
}

/// `State::empty`, the empty end of `range_state`: no cursor and nothing remaining.
pub proof fn state_empty_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat)
    requires valid(t, h, true), inj(t, h, ids),
    ensures state_ok(t, h, ids, Ends { front: None, back: None }), own_inv(t, h, qf, i, qb, j, 0),
{
}

/// `State::clone`: the copy holds the same cursors and count, so it keeps the invariant.
pub proof fn state_copy_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, st: Ends, qf: Seq<nat>, i: nat,
    qb: Seq<nat>, j: nat, rem: nat)
    requires state_ok(t, h, ids, st), own_inv(t, h, qf, i, qb, j, rem),
    ensures state_ok(t, h, ids, Ends { front: st.front, back: st.back }), own_inv(t, h, qf, i, qb, j, rem),
{
}

/// The peek state of `ExtractIf::fmt`: the front cursor at both ends, one pair remaining
/// when the front is present and the state is not exhausted, none otherwise.
pub proof fn peek_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, st: Ends, qf: Seq<nat>, i: nat,
    qb: Seq<nat>, j: nat, rem: nat)
    requires state_ok(t, h, ids, st), own_inv(t, h, qf, i, qb, j, rem),
    ensures state_ok(t, h, ids, Ends { front: st.front, back: st.front }),
        own_inv(t, h, qf, i, qf, i, if rem > 0 { 1 } else { 0 }),
{
}

/// `into_iter` takes the root and stores `len == 0`; the height word stays, and without a
/// root the map holds no pair at any height.
pub proof fn forgotten_map_words(h: nat)
    ensures map_pairs(None, h) == 0,
{
}

}
}

// Part H: the range and view words. `BorrowState::interval` (from `try_range`
// and `try_range_mut`) reads the child next to an internal endpoint pair; a
// `NodeView` (from `root_view`, then `NodeView::child`) names a node of the
// borrowed map's valid tree at the height that remains below it.
pub mod view_model {
use vstd::prelude::*;
use super::*;
use super::iter_model::*;
verus! {

/// An endpoint of a range state names a pair of a node with at most 11
/// pairs; the node is internal exactly when the cursor height is positive,
/// and then the child next to the pair on either side exists.
pub proof fn interval_words(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, c: Cur, q: Seq<nat>)
    requires valid(t, h, true), names(t, h, ids, c, q),
    ensures c.idx < at(t, q).count, at(t, q).count <= 11, (c.ht > 0) == (q.len() < h),
        c.ht > 0 ==> npath(t, h, q.push(c.idx)) && npath(t, h, q.push(c.idx + 1)),
{
    valid_is_loose(t, h, true);
    at_loose(t, h, q);
    if c.ht > 0 {
        push_step(t, h, q, c.idx);
        push_step(t, h, q, c.idx + 1);
    }
}

/// A view: the node at path `q` with `ht` levels below it.
pub open spec fn view_at(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, id: int, ht: nat, q: Seq<nat>) -> bool {
    npath(t, h, q) && ids(q) == id && ht + q.len() == h
}

/// `root_view`: the root at the map height.
pub proof fn root_view_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int)
    requires valid(t, h, true),
    ensures view_at(t, h, ids, ids(Seq::<nat>::empty()), h, Seq::<nat>::empty()),
{
}

/// `NodeView::keys`, `values` and the count read of `child`: a viewed node
/// has at most 11 pairs.
pub proof fn view_count_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, id: int, ht: nat, q: Seq<nat>)
    requires valid(t, h, true), view_at(t, h, ids, id, ht, q),
    ensures at(t, q).count <= 11,
{
    valid_is_loose(t, h, true);
    at_loose(t, h, q);
}

/// `NodeView::child` with a positive height and `index <= count`: the node is
/// internal, edge `index` exists, and the child view names that child one
/// level lower.
pub proof fn view_child_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, id: int, ht: nat, q: Seq<nat>,
    index: nat)
    requires valid(t, h, true), view_at(t, h, ids, id, ht, q), ht > 0, index <= at(t, q).count,
    ensures q.len() < h, index < at(t, q).kids.len(),
        view_at(t, h, ids, ids(q.push(index)), (ht - 1) as nat, q.push(index)),
{
    valid_is_loose(t, h, true);
    at_loose(t, h, q);
    push_step(t, h, q, index);
}

}
}

pub mod search_model {
use vstd::prelude::*;
use super::*;
use super::iter_model::*;
verus! {

// Part I: the search and parent-walk positions (issue #16 unit 3, group A).
// The node the product reads at each step is named by a path of the model
// tree; its address is `ids` of that path (the reviewed child-link projection
// of parts E to H), and a parent link is `par` of an address (`linked`).

/// The path of indices `BTreeMap::search` follows: one index per visited
/// node, the last one the pair (found) or the leaf edge (vacant).
pub open spec fn spath(t: Tree, h: nat, reply: spec_fn(nat, nat) -> Reply) -> Seq<nat> {
    match m_search(t, h, reply) { Searched::Pair(p) => p, Searched::Edge(p) => p }
}

pub proof fn npath_prefix(t: Tree, h: nat, q: Seq<nat>, k: nat)
    requires npath(t, h, q), k <= q.len(),
    ensures npath(t, h, q.subrange(0, k as int)),
    decreases q.len() - k,
{
    if k < q.len() {
        prefix_step(t, h, q);
        let p = q.subrange(0, q.len() - 1);
        npath_prefix(t, h, p, k);
        assert(p.subrange(0, k as int) =~= q.subrange(0, k as int));
    } else {
        assert(q.subrange(0, k as int) =~= q);
    }
}

/// The `k`-th node `search` visits is on a path of the tree with at most 11
/// pairs, `k` levels below the root; when the search goes on below it, the
/// edge it takes exists.
pub proof fn search_level_ok(t: Tree, h: nat, reply: spec_fn(nat, nat) -> Reply, k: nat)
    requires valid(t, h, true), k < spath(t, h, reply).len(),
    ensures ({
        let s = spath(t, h, reply);
        let q = s.subrange(0, k as int);
        npath(t, h, q) && q.len() == k && k <= h && at(t, q).count <= 11
            && (k + 1 < s.len() ==> npath(t, h, s.subrange(0, k + 1 as int)) && s[k as int] <= at(t, q).count)
    }),
{
    valid_is_loose(t, h, true);
    search_paths_ok(t, h, true, reply);
    let s = spath(t, h, reply);
    let n = (s.len() - 1) as nat;
    match m_search(t, h, reply) {
        Searched::Pair(p) => { pair_node(t, h, p); },
        Searched::Edge(p) => { edge_node(t, h, p); assert(s.subrange(0, h as int).len() == n); },
    }
    assert(npath(t, h, s.subrange(0, n as int)));
    npath_prefix(t, h, s.subrange(0, n as int), k);
    assert(s.subrange(0, n as int).subrange(0, k as int) =~= s.subrange(0, k as int));
    let q = s.subrange(0, k as int);
    at_loose(t, h, q);
    if k + 1 < s.len() {
        npath_prefix(t, h, s.subrange(0, n as int), k + 1);
        assert(s.subrange(0, n as int).subrange(0, k + 1 as int) =~= s.subrange(0, k + 1 as int));
        assert(s.subrange(0, k + 1 as int) =~= q.push(s[k as int]));
        push_step(t, h, q, s[k as int]);
    }
}

/// `Search::Found(c)`: the cursor names a pair of a node with at most 11
/// pairs. `Search::Vacant(Some(c))`: a leaf edge of a node on a path.
pub proof fn search_found_ok(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, reply: spec_fn(nat, nat) -> Reply)
    requires valid(t, h, true),
    ensures match m_search(t, h, reply) {
        Searched::Pair(p) => ({
            let q = p.subrange(0, p.len() - 1);
            names(t, h, ids, Cur { id: ids(q), idx: p[p.len() - 1], ht: (h - q.len()) as nat }, q)
                && at(t, q).count <= 11
        }),
        Searched::Edge(p) => ({
            let q = p.subrange(0, h as int);
            npath(t, h, q) && q.len() == h && p[h as int] <= at(t, q).count && at(t, q).count <= 11
                && at(t, q).kids.len() == 0
        }),
    },
{
    valid_is_loose(t, h, true);
    search_paths_ok(t, h, true, reply);
    match m_search(t, h, reply) {
        Searched::Pair(p) => {
            pair_node(t, h, p);
            at_loose(t, h, p.subrange(0, p.len() - 1));
        },
        Searched::Edge(p) => {
            edge_node(t, h, p);
            at_loose(t, h, p.subrange(0, h as int));
        },
    }
}

/// `node::parent` of a node on a path: none at the root, else the node one
/// edge up and the edge index, which is at most that node's count (<= 11).
pub proof fn parent_up(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, par: spec_fn(int) -> Option<(int, nat)>,
    q: Seq<nat>)
    requires valid(t, h, true), linked(t, h, ids, par), npath(t, h, q),
    ensures q.len() <= h, at(t, q).count <= 11,
        q.len() == 0 ==> par(ids(q)) is None,
        q.len() > 0 ==> ({
            let p = q.subrange(0, q.len() - 1);
            par(ids(q)) == Some((ids(p), q[q.len() - 1])) && npath(t, h, p)
                && q[q.len() - 1] <= at(t, p).count && at(t, p).count <= 11
        }),
{
    valid_is_loose(t, h, true);
    at_loose(t, h, q);
    if q.len() == 0 {
        assert(q =~= Seq::<nat>::empty());
    } else {
        let p = q.subrange(0, q.len() - 1);
        prefix_step(t, h, q);
        at_loose(t, h, p);
        assert(npath(t, h, q) && q.len() > 0);
    }
}

/// `count_subtree` at a node on a path: at most 11 pairs; when internal, its
/// edges `0..=count` exist and the count plus the pairs of any prefix of its
/// children is at most the pairs of the whole tree.
pub proof fn count_ok(t: Tree, h: nat, q: Seq<nat>, j: nat)
    requires loose(t, h), npath(t, h, q), q.len() < h, j <= at(t, q).count + 1,
    ensures at(t, q).count <= 11, at(t, q).kids.len() == at(t, q).count + 1,
        j <= at(t, q).count ==> npath(t, h, q.push(j)),
        at(t, q).count + kpairs(at(t, q).kids, (h - q.len() - 1) as nat, j) <= pairs(t, h),
{
    at_loose(t, h, q);
    let n = at(t, q);
    let g = (h - q.len()) as nat;
    if j <= n.count {
        push_step(t, h, q, j);
    }
    prefix_pairs(n.kids, (g - 1) as nat, j, (n.count + 1) as nat);
    rank_model::whole_in(t, h, q);
}

proof fn prefix_pairs(s: Seq<Tree>, h: nat, a: nat, b: nat)
    requires a <= b,
    ensures kpairs(s, h, a) <= kpairs(s, h, b),
    decreases b,
{
    if a < b {
        prefix_pairs(s, h, a, (b - 1) as nat);
    }
}

/// `first_key_value` / `last_key_value`: the cursor `Cursor::first` or
/// `Cursor::last` returns from the root names a pair of the tree.
pub proof fn first_names(t: Tree, h: nat, ids: spec_fn(Seq<nat>) -> int, last: bool)
    requires valid(t, h, true),
    ensures match m_first(t, h, last) {
        Some((d, j)) => names(t, h, ids, Cur { id: ids(d), idx: j, ht: 0 }, d) && at(t, d).count <= 11,
        None => true,
    },
{
    valid_is_loose(t, h, true);
    ends_ok(t, h, last);
    at_loose(t, h, down(t, h, last));
}

}
}

/// Part J: the cursor an insert returns (issue #16 unit 3, group A, found_slot; coordinator decision of
/// 2026-12-19). `commit_fit` and `commit_insert` return the leaf (or its new right half) that holds the
/// inserted pair, at the inserted index. The model names that leaf piece (`piece`) and gives the path
/// at which it stands in the tree after every split above it (`root_q`); a split above the leaf moves
/// whole subtrees, so the piece itself is unchanged.
pub mod insert_cursor_model {
use vstd::prelude::*;
use super::*;
use super::iter_model::*;
verus! {

/// The leaf piece holding the inserted pair, and the pair's index in it (`place` at the leaf).
pub open spec fn piece(t: Tree, h: nat, path: Seq<nat>) -> (Tree, nat)
    decreases h,
{
    if h == 0 {
        let e = path[0];
        match place(t, e, None) {
            Ins::Fit(n) => (n, e),
            Ins::Split(l, r) => if e <= splitpoint(e) { (l, e) } else { (r, (e - (splitpoint(e) + 1)) as nat) },
        }
    } else {
        piece(t.kids[path[0] as int], (h - 1) as nat, path.subrange(1, path.len() as int))
    }
}

/// Where the piece stands in the result of `ins`: on the right half of a split (`true`) or not, and
/// the path below that half.
pub open spec fn ins_q(t: Tree, h: nat, path: Seq<nat>) -> (bool, Seq<nat>)
    decreases h,
{
    let e = path[0];
    if h == 0 {
        if t.count < 11 { (false, Seq::empty()) } else { (e > splitpoint(e), Seq::empty()) }
    } else {
        let rest = path.subrange(1, path.len() as int);
        let (s, qc) = ins_q(t.kids[e as int], (h - 1) as nat, rest);
        match ins(t.kids[e as int], (h - 1) as nat, rest) {
            Ins::Fit(_) => (false, seq![e] + qc),
            Ins::Split(_, _) => {
                let j: nat = if s { e + 1 } else { e };
                if t.count < 11 { (false, seq![j] + qc) }
                else if e <= splitpoint(e) { (false, seq![j] + qc) }
                else { (true, seq![(j - (splitpoint(e) + 1)) as nat] + qc) }
            },
        }
    }
}

/// The path of the piece in the tree `insert_root` gives.
pub open spec fn root_q(t: Tree, h: nat, path: Seq<nat>) -> Seq<nat> {
    let (s, q) = ins_q(t, h, path);
    match ins(t, h, path) {
        Ins::Fit(_) => q,
        Ins::Split(_, _) => seq![if s { 1nat } else { 0nat }] + q,
    }
}

proof fn npath_cons(t: Tree, h: nat, j: nat, q: Seq<nat>)
    requires h > 0, j < t.kids.len(), npath(t.kids[j as int], (h - 1) as nat, q),
    ensures npath(t, h, seq![j] + q), at(t, seq![j] + q) == at(t.kids[j as int], q), (seq![j] + q).len() == q.len() + 1,
{
    let p = seq![j] + q;
    assert(p.subrange(1, p.len() as int) =~= q);
    assert(p[0] == j);
}

/// One level of `ins`: the piece stands at `ins_q` in the half it names, at the leaf level below it.
pub proof fn ins_piece(t: Tree, h: nat, root: bool, path: Seq<nat>)
    requires valid(t, h, root), path_ok(t, h, path),
    ensures ({
        let (s, q) = ins_q(t, h, path);
        let (p, i) = piece(t, h, path);
        &&& q.len() == h && i < p.count
        &&& match ins(t, h, path) {
            Ins::Fit(c) => !s && npath(c, h, q) && at(c, q) == p,
            Ins::Split(l, r) => if s { npath(r, h, q) && at(r, q) == p } else { npath(l, h, q) && at(l, q) == p },
        }
    }),
    decreases h,
{
    let e = path[0];
    if h == 0 {
        place_returns_the_pair(t, e, None);
    } else {
        let rest = path.subrange(1, path.len() as int);
        let c = t.kids[e as int];
        assert(t.kids.len() == t.count + 1);
        assert(valid(c, (h - 1) as nat, false));
        ins_piece(c, (h - 1) as nat, false, rest);
        let (s, qc) = ins_q(c, (h - 1) as nat, rest);
        match ins(c, (h - 1) as nat, rest) {
            Ins::Fit(cc) => {
                let u = Tree { count: t.count, kids: t.kids.update(e as int, cc) };
                assert(u.kids[e as int] == cc);
                npath_cons(u, h, e, qc);
            },
            Ins::Split(l, r) => {
                let pp = Tree { count: t.count, kids: t.kids.update(e as int, l) };
                let half = if s { r } else { l };
                let j: nat = if s { e + 1 } else { e };
                if t.count < 11 {
                    let u = m_insert(pp, e, Some(r));
                    assert(u.kids[j as int] == half);
                    npath_cons(u, h, j, qc);
                } else {
                    let mid = splitpoint(e);
                    let (lo, hi) = m_split(pp, mid);
                    if e <= mid {
                        let u = m_insert(lo, e, Some(r));
                        assert(lo.kids[e as int] == l);
                        assert(u.kids[j as int] == half);
                        npath_cons(u, h, j, qc);
                    } else {
                        let e2 = (e - (mid + 1)) as nat;
                        let u = m_insert(hi, e2, Some(r));
                        assert(hi.kids[e2 as int] == l);
                        let j2 = (j - (mid + 1)) as nat;
                        assert(u.kids[j2 as int] == half);
                        npath_cons(u, h, j2, qc);
                    }
                }
            },
        }
    }
}

/// `commit_fit` / `commit_insert` return a cursor that names the inserted pair: the returned leaf
/// piece stands at a leaf path of the tree `insert_root` gives (every split above it moves it whole),
/// and the returned index is below its count.
pub proof fn insert_returns_the_pair(t: Tree, h: nat, path: Seq<nat>)
    requires valid(t, h, true), path_ok(t, h, path),
    ensures ({
        let (u, h2) = insert_root(t, h, path);
        let q = root_q(t, h, path);
        let (p, i) = piece(t, h, path);
        npath(u, h2, q) && q.len() == h2 && at(u, q) == p && i < p.count
    }),
{
    ins_piece(t, h, true, path);
    let (s, q) = ins_q(t, h, path);
    match ins(t, h, path) {
        Ins::Fit(_) => {},
        Ins::Split(l, r) => {
            let u = m_insert(Tree { count: 0, kids: seq![l] }, 0, Some(r));
            let j: nat = if s { 1 } else { 0 };
            assert(u.kids[0] == l && u.kids[1] == r);
            npath_cons(u, h + 1, j, q);
        },
    }
}

}
}

pub mod retire_model {
use vstd::prelude::*;
use super::*;
use super::iter_model::*;
use super::rank_model::*;
verus! {

// Part K: the retire history of an owning iterator (coordinator decision of 2026-12-20,
// retire_chain). The model tree is the tree at `IntoIter` creation; the product frees or
// reuses a node when `advance_owned` retires it. `r` is a ghost set of the paths retired so
// far. `dead_ok` says each of them lies outside the live ranks `[a, b]`, so a node that meets
// the live ranks was never retired. Every step reads and retires only nodes that meet the
// live ranks before it, and leaves every retired node outside the live ranks after it: no
// node is read after it is retired, and none is retired twice.
pub open spec fn dead_ok(t: Tree, h: nat, r: ISet<Seq<nat>>, a: nat, b: nat) -> bool {
    forall|q: Seq<nat>| #[trigger] r.contains(q) ==> npath(t, h, q) && !meets(t, h, q, a, b + 1)
}

/// The nodes the parent walk of a front step retires: the prefixes of the taken pair's path
/// longer than the path of the next pair (none when the step descends or stays in the leaf).
pub open spec fn front_walk(qf: Seq<nat>, q2: Seq<nat>) -> ISet<Seq<nat>> {
    ISet::new(|p: Seq<nat>| q2.len() < p.len() <= qf.len() && p == qf.subrange(0, p.len() as int))
}

/// The nodes the parent walk of a back step retires (mirror of `front_walk`).
pub open spec fn back_walk(qb: Seq<nat>, q2: Seq<nat>) -> ISet<Seq<nat>> {
    ISet::new(|p: Seq<nat>| q2.len() < p.len() <= qb.len() && p == qb.subrange(0, p.len() as int))
}

/// `advance_owned` (front, `remaining > 1`): the step reads the prefixes of the taken pair's
/// path and of the next pair's path, none of them retired; it retires `front_walk`, none of
/// them retired before; afterwards every retired node is outside the new live ranks.
pub proof fn retire_front(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat, rem: nat, r: ISet<Seq<nat>>)
    requires own_inv(t, h, qf, i, qb, j, rem), rem > 1, dead_ok(t, h, r, prank(t, h, qf, i), prank(t, h, qb, j)),
    ensures match m_next(t, h, qf, i) {
        Some((q2, i2)) =>
            (forall|n: int| 0 <= n <= qf.len() ==> !r.contains(#[trigger] qf.subrange(0, n)))
            && (forall|n: int| 0 <= n <= q2.len() ==> !r.contains(#[trigger] q2.subrange(0, n)))
            && dead_ok(t, h, r.union(front_walk(qf, q2)), prank(t, h, q2, i2), prank(t, h, qb, j)),
        None => false,
    },
{
    valid_is_loose(t, h, true);
    own_front(t, h, qf, i, qb, j);
    let a = prank(t, h, qf, i);
    let b = prank(t, h, qb, j);
    match m_next(t, h, qf, i) {
        Some((q2, i2)) => {
            assert forall|n: int| 0 <= n <= qf.len() implies !r.contains(#[trigger] qf.subrange(0, n)) by {
                contains(t, h, qf, i, n as nat);
            }
            assert forall|n: int| 0 <= n <= q2.len() implies !r.contains(#[trigger] q2.subrange(0, n)) by {
                contains(t, h, q2, i2, n as nat);
            }
            let w = front_walk(qf, q2);
            assert forall|q: Seq<nat>| #[trigger] r.union(w).contains(q)
                implies npath(t, h, q) && !meets(t, h, q, a + 1, b + 1) by {
                if w.contains(q) {
                    contains(t, h, qf, i, q.len());
                    assert(off(t, h, qf.subrange(0, q.len() as int)) + sz(t, h, qf.subrange(0, q.len() as int)) == a + 1);
                }
            }
        },
        None => {},
    }
}

/// `advance_owned` (back, `remaining > 1`): the mirror of `retire_front`.
pub proof fn retire_back(t: Tree, h: nat, qf: Seq<nat>, i: nat, qb: Seq<nat>, j: nat, rem: nat, r: ISet<Seq<nat>>)
    requires own_inv(t, h, qf, i, qb, j, rem), 1 < rem, dead_ok(t, h, r, prank(t, h, qf, i), prank(t, h, qb, j)),
    ensures match m_prev(t, h, qb, j) {
        Some((q2, j2)) =>
            (forall|n: int| 0 <= n <= qb.len() ==> !r.contains(#[trigger] qb.subrange(0, n)))
            && (forall|n: int| 0 <= n <= q2.len() ==> !r.contains(#[trigger] q2.subrange(0, n)))
            && dead_ok(t, h, r.union(back_walk(qb, q2)), prank(t, h, qf, i), prank(t, h, q2, j2)),
        None => false,
    },
{
    valid_is_loose(t, h, true);
    own_back(t, h, qf, i, qb, j);
    let a = prank(t, h, qf, i);
    let b = prank(t, h, qb, j);
    match m_prev(t, h, qb, j) {
        Some((q2, j2)) => {
            assert forall|n: int| 0 <= n <= qb.len() implies !r.contains(#[trigger] qb.subrange(0, n)) by {
                contains(t, h, qb, j, n as nat);
            }
            assert forall|n: int| 0 <= n <= q2.len() implies !r.contains(#[trigger] q2.subrange(0, n)) by {
                contains(t, h, q2, j2, n as nat);
            }
            let w = back_walk(qb, q2);
            assert forall|q: Seq<nat>| #[trigger] r.union(w).contains(q)
                implies npath(t, h, q) && !meets(t, h, q, a, b) by {
                if w.contains(q) {
                    contains(t, h, qb, j, q.len());
                    assert(off(t, h, qb.subrange(0, q.len() as int)) == b);
                }
            }
        },
        None => {},
    }
}

/// `advance_owned` with `remaining == 1`: the final walk reads and retires every prefix of the
/// last pair's path (front and back name the same rank), none of them retired before.
pub proof fn retire_last(t: Tree, h: nat, q: Seq<nat>, i: nat, r: ISet<Seq<nat>>)
    requires valid(t, h, true), npath(t, h, q), i < at(t, q).count,
        dead_ok(t, h, r, prank(t, h, q, i), prank(t, h, q, i)),
    ensures forall|n: int| 0 <= n <= q.len() ==> !r.contains(#[trigger] q.subrange(0, n)),
{
    valid_is_loose(t, h, true);
    assert forall|n: int| 0 <= n <= q.len() implies !r.contains(#[trigger] q.subrange(0, n)) by {
        contains(t, h, q, i, n as nat);
    }
}

/// The height a retire walk passes with its `k`-th node: the walk starts at the cursor's
/// height `h - q.len()` and adds one per parent step, so the `k`-th node `q[..len - k]` gets
/// `h - q.len() + k`, its own height; the height is 0 exactly for a leaf, the layout kind
/// `node::layout` selects.
pub open spec fn walk_ht(h: nat, q: Seq<nat>, k: nat) -> nat { ((h - q.len()) as nat + k) as nat }

pub proof fn walk_height(t: Tree, h: nat, q: Seq<nat>, k: nat)
    requires valid(t, h, true), npath(t, h, q), k <= q.len(),
    ensures ({
        let p = q.subrange(0, q.len() - k);
        npath(t, h, p) && walk_ht(h, q, k) + p.len() == h
            && (walk_ht(h, q, k) == 0 <==> at(t, p).kids.len() == 0)
    }),
{
    valid_is_loose(t, h, true);
    at_loose(t, h, q);
    let p = q.subrange(0, q.len() - k);
    prefix_in(t, h, q, (q.len() - k) as nat);
    at_loose(t, h, p);
}

}
}
pub mod destroy_model {
use vstd::prelude::*;
use super::*;
use super::iter_model::*;
use super::search_model::npath_prefix;
verus! {

// Part L: the destruction of an owned subtree (owner decision of 2026-12-21, group C). A
// `NodeGuard` owns the node at path `q` of the tree `x` being destroyed: the pairs below `p`
// and the children below `c`. `fr` is a ghost set of the node paths freed so far and `dr` of
// the pairs `(node path, index)` dropped so far. `drain` destroys the children from `c - 1`
// down to 0, then drops the pairs from `p - 1` down to 0, recording each decrement before the
// call; `Cleanup` then frees the node. The top node may be partial (the error return of
// `clone_node`: its count is the pairs written so far and its children the subtrees attached so
// far); every child is a complete (`loose`) subtree. On the resume path after a K/V `Drop` or a
// clone closure unwinds, the item whose call unwound counts as consumed: that is the trusted
// Rust language unwind and ownership rule (owner decision of 2026-12-21, `+lang-unwind`), not a
// solver fact; given it, the resume path makes the same transitions as the normal path.

/// `r` is `q` or a path below it.
pub open spec fn ext(q: Seq<nat>, r: Seq<nat>) -> bool {
    q.len() <= r.len() && r.subrange(0, q.len() as int) == q
}

/// The top of an owned subtree: closed count, at most `count + 1` children, children only above
/// the leaf level, and every child a complete subtree.
pub open spec fn shape(x: Tree, hx: nat) -> bool {
    x.count <= 11 && x.kids.len() <= x.count + 1 && (x.kids.len() > 0 ==> hx > 0)
        && forall|j: int| 0 <= j < x.kids.len() ==> loose(#[trigger] x.kids[j], (hx - 1) as nat)
}

/// Nothing at or below `q` is freed or dropped.
pub open spec fn untouched(fr: ISet<Seq<nat>>, dr: ISet<(Seq<nat>, nat)>, q: Seq<nat>) -> bool {
    (forall|r: Seq<nat>| #[trigger] ext(q, r) ==> !fr.contains(r))
        && (forall|r: Seq<nat>, i: nat| #[trigger] dr.contains((r, i)) ==> !ext(q, r))
}

/// Every node at or below `q` is freed and every pair of it dropped.
pub open spec fn gone(x: Tree, hx: nat, fr: ISet<Seq<nat>>, dr: ISet<(Seq<nat>, nat)>, q: Seq<nat>) -> bool {
    forall|r: Seq<nat>| #[trigger] ext(q, r) && npath(x, hx, r) ==> fr.contains(r)
        && forall|i: nat| i < at(x, r).count ==> #[trigger] dr.contains((r, i))
}

/// The guard of the node at `q` owns exactly the pairs below `p` and the children below `c`;
/// everything past the prefix is consumed, and the node itself is not freed.
pub open spec fn gok(x: Tree, hx: nat, q: Seq<nat>, p: nat, c: nat, fr: ISet<Seq<nat>>,
                     dr: ISet<(Seq<nat>, nat)>) -> bool {
    npath(x, hx, q) && p <= at(x, q).count && c <= at(x, q).kids.len() && (c > 0 ==> p == at(x, q).count)
        && !fr.contains(q)
        && (forall|i: nat| i < p ==> !#[trigger] dr.contains((q, i)))
        && (forall|i: nat| p <= i < at(x, q).count ==> #[trigger] dr.contains((q, i)))
        && (forall|j: nat| j < c ==> untouched(fr, dr, #[trigger] q.push(j)))
        && (forall|j: nat| c <= j < at(x, q).kids.len() ==> gone(x, hx, fr, dr, #[trigger] q.push(j)))
}

/// `fr2`/`dr2` differ from `fr`/`dr` only at or below `s`.
pub open spec fn frame(fr: ISet<Seq<nat>>, dr: ISet<(Seq<nat>, nat)>, fr2: ISet<Seq<nat>>,
                       dr2: ISet<(Seq<nat>, nat)>, s: Seq<nat>) -> bool {
    (forall|r: Seq<nat>| !ext(s, r) ==> (#[trigger] fr2.contains(r) == fr.contains(r)))
        && (forall|r: Seq<nat>, i: nat| !ext(s, r) ==> (#[trigger] dr2.contains((r, i)) == dr.contains((r, i))))
}

proof fn ext_push(q: Seq<nat>, j: nat, k: nat, r: Seq<nat>)
    requires ext(q.push(j), r), ext(q.push(k), r),
    ensures j == k,
{
    assert(r[q.len() as int] == r.subrange(0, q.len() + 1 as int)[q.len() as int]);
    assert(q.push(j)[q.len() as int] == j);
    assert(q.push(k)[q.len() as int] == k);
}

proof fn ext_trans(q: Seq<nat>, s: Seq<nat>, r: Seq<nat>)
    requires ext(q, s), ext(s, r),
    ensures ext(q, r),
{
    assert(r.subrange(0, q.len() as int) =~= r.subrange(0, s.len() as int).subrange(0, q.len() as int));
}

proof fn ext_push_of(q: Seq<nat>, j: nat)
    ensures ext(q, q.push(j)), !ext(q.push(j), q),
{
    assert(q.push(j).subrange(0, q.len() as int) =~= q);
}

/// The node at `q` of an owned subtree: its shape, and for a node below the top its completeness.
pub proof fn node_shape(x: Tree, hx: nat, q: Seq<nat>)
    requires shape(x, hx), npath(x, hx, q),
    ensures
        q.len() <= hx,
        at(x, q).count <= 11,
        at(x, q).kids.len() <= at(x, q).count + 1,
        at(x, q).kids.len() > 0 ==> q.len() < hx,
        forall|j: int| 0 <= j < at(x, q).kids.len() ==> loose(#[trigger] at(x, q).kids[j], (hx - q.len() - 1) as nat),
        q.len() > 0 ==> loose(at(x, q), (hx - q.len()) as nat),
{
    if q.len() > 0 {
        let s = q.subrange(1, q.len() as int);
        assert(q =~= seq![q[0]] + s);
        assert(at(x, q) == at(x.kids[q[0] as int], s));
        assert(npath(x.kids[q[0] as int], (hx - 1) as nat, s));
        at_loose(x.kids[q[0] as int], (hx - 1) as nat, s);
        let y = at(x, q);
        if y.kids.len() > 0 {
            assert(y.kids.len() == y.count + 1);
        }
        assert forall|j: int| 0 <= j < y.kids.len() implies loose(#[trigger] y.kids[j], (hx - q.len() - 1) as nat) by {
            assert((hx - q.len() - 1) as nat == ((hx - 1) as nat - s.len() - 1) as nat);
        }
    }
}

/// `destroy` (whole node, `pairs: len`, `children: if height == 0 { 0 } else { len + 1 }`) and
/// the error return of `clone_node` (`pairs` = the count written, `children` = the children
/// attached): an untouched node starts its guard owning exactly its pairs and children.
pub proof fn guard_start(x: Tree, hx: nat, q: Seq<nat>, fr: ISet<Seq<nat>>, dr: ISet<(Seq<nat>, nat)>)
    requires shape(x, hx), npath(x, hx, q), untouched(fr, dr, q),
    ensures
        gok(x, hx, q, at(x, q).count, at(x, q).kids.len(), fr, dr),
        at(x, q).count <= 11,
        loose(at(x, q), (hx - q.len()) as nat) ==>
            at(x, q).kids.len() == (if hx - q.len() == 0 { 0 } else { at(x, q).count + 1 }),
{
    node_shape(x, hx, q);
    let y = at(x, q);
    assert(ext(q, q)) by { assert(q.subrange(0, q.len() as int) =~= q); }
    assert forall|i: nat| i < y.count implies !#[trigger] dr.contains((q, i)) by {
        assert(ext(q, q)) by { assert(q.subrange(0, q.len() as int) =~= q); }
    }
    assert forall|j: nat| j < y.kids.len() implies untouched(fr, dr, #[trigger] q.push(j)) by {
        ext_push_of(q, j);
        assert forall|r: Seq<nat>| #[trigger] ext(q.push(j), r) implies !fr.contains(r) by {
            ext_trans(q, q.push(j), r);
        }
        assert forall|r: Seq<nat>, i: nat| #[trigger] dr.contains((r, i)) implies !ext(q.push(j), r) by {
            if ext(q.push(j), r) { ext_trans(q, q.push(j), r); }
        }
    }
}

/// `drain`, child step: with `c > 0` the guarded node is internal, child `c - 1` is an
/// initialized edge whose subtree is complete at height `h - 1` and untouched, so
/// `destroy(child(node, c - 1), h - 1)` gets its premise.
pub proof fn drain_child(x: Tree, hx: nat, q: Seq<nat>, p: nat, c: nat, fr: ISet<Seq<nat>>,
                         dr: ISet<(Seq<nat>, nat)>)
    requires shape(x, hx), gok(x, hx, q, p, c, fr, dr), c > 0,
    ensures
        q.len() < hx,
        (c - 1) < at(x, q).kids.len(),
        npath(x, hx, q.push((c - 1) as nat)),
        at(x, q.push((c - 1) as nat)) == at(x, q).kids[c - 1],
        loose(at(x, q.push((c - 1) as nat)), (hx - q.len() - 1) as nat),
        untouched(fr, dr, q.push((c - 1) as nat)),
{
    node_shape(x, hx, q);
    push_step(x, hx, q, (c - 1) as nat);
}

/// `drain`, after the child step (returned, or unwound under `+lang-unwind`): the decrement was
/// recorded before the call, the child's subtree is consumed and nothing outside it changed, so
/// the guard owns exactly the shorter prefix.
pub proof fn drain_child_after(x: Tree, hx: nat, q: Seq<nat>, p: nat, c: nat, fr: ISet<Seq<nat>>,
                               dr: ISet<(Seq<nat>, nat)>, fr2: ISet<Seq<nat>>, dr2: ISet<(Seq<nat>, nat)>)
    requires shape(x, hx), gok(x, hx, q, p, c, fr, dr), c > 0,
        frame(fr, dr, fr2, dr2, q.push((c - 1) as nat)),
        gone(x, hx, fr2, dr2, q.push((c - 1) as nat)),
    ensures gok(x, hx, q, p, (c - 1) as nat, fr2, dr2),
{
    let s = q.push((c - 1) as nat);
    ext_push_of(q, (c - 1) as nat);
    assert forall|i: nat| i < p implies !#[trigger] dr2.contains((q, i)) by {}
    assert forall|i: nat| p <= i < at(x, q).count implies #[trigger] dr2.contains((q, i)) by {}
    assert forall|j: nat| j < (c - 1) as nat implies untouched(fr2, dr2, #[trigger] q.push(j)) by {
        assert(untouched(fr, dr, q.push(j)));
        assert forall|r: Seq<nat>| #[trigger] ext(q.push(j), r) implies !fr2.contains(r) by {
            if ext(s, r) { ext_push(q, j, (c - 1) as nat, r); }
        }
        assert forall|r: Seq<nat>, i: nat| #[trigger] dr2.contains((r, i)) implies !ext(q.push(j), r) by {
            if ext(q.push(j), r) && ext(s, r) { ext_push(q, j, (c - 1) as nat, r); }
        }
    }
    assert forall|j: nat| (c - 1) as nat <= j < at(x, q).kids.len() implies gone(x, hx, fr2, dr2, #[trigger] q.push(j)) by {
        if j != (c - 1) as nat {
            assert(gone(x, hx, fr, dr, q.push(j)));
            assert forall|r: Seq<nat>| #[trigger] ext(q.push(j), r) && npath(x, hx, r) implies fr2.contains(r)
                && forall|i: nat| i < at(x, r).count ==> #[trigger] dr2.contains((r, i)) by {
                if ext(s, r) { ext_push(q, j, (c - 1) as nat, r); }
            }
        }
    }
}

/// `drain`, pair step: with every child consumed and `p > 0`, pair `p - 1` is an initialized,
/// undropped pair of a node not yet freed, so `drop_pair(node, p - 1)` gets its premise; the
/// decrement is recorded before the call and afterwards the guard owns the shorter prefix.
pub proof fn drain_pair(x: Tree, hx: nat, q: Seq<nat>, p: nat, fr: ISet<Seq<nat>>, dr: ISet<(Seq<nat>, nat)>)
    requires shape(x, hx), gok(x, hx, q, p, 0, fr, dr), p > 0,
    ensures
        (p - 1) < at(x, q).count,
        at(x, q).count <= 11,
        !dr.contains((q, (p - 1) as nat)),
        !fr.contains(q),
        gok(x, hx, q, (p - 1) as nat, 0, fr, dr.insert((q, (p - 1) as nat))),
{
    node_shape(x, hx, q);
    let d2 = dr.insert((q, (p - 1) as nat));
    assert forall|i: nat| i < (p - 1) as nat implies !#[trigger] d2.contains((q, i)) by {}
    assert forall|i: nat| (p - 1) as nat <= i < at(x, q).count implies #[trigger] d2.contains((q, i)) by {}
    assert forall|j: nat| 0 <= j < at(x, q).kids.len() implies gone(x, hx, fr, d2, #[trigger] q.push(j)) by {
        assert(gone(x, hx, fr, dr, q.push(j)));
    }
}

/// `Cleanup`: once `drain` left no pair and no child, every pair of the node is dropped and every
/// child consumed, and the node is not yet freed; freeing it consumes its whole subtree exactly once.
pub proof fn cleanup_free(x: Tree, hx: nat, q: Seq<nat>, fr: ISet<Seq<nat>>, dr: ISet<(Seq<nat>, nat)>)
    requires shape(x, hx), gok(x, hx, q, 0, 0, fr, dr),
    ensures
        !fr.contains(q),
        forall|i: nat| i < at(x, q).count ==> #[trigger] dr.contains((q, i)),
        forall|j: nat| j < at(x, q).kids.len() ==> gone(x, hx, fr, dr, #[trigger] q.push(j)),
        gone(x, hx, fr.insert(q), dr, q),
{
    let f2 = fr.insert(q);
    assert forall|r: Seq<nat>| #[trigger] ext(q, r) && npath(x, hx, r) implies f2.contains(r)
        && forall|i: nat| i < at(x, r).count ==> #[trigger] dr.contains((r, i)) by {
        if r != q {
            assert(r.len() > q.len()) by {
                if r.len() == q.len() { assert(r =~= r.subrange(0, q.len() as int)); }
            }
            let j = r[q.len() as int];
            assert(ext(q.push(j), r)) by {
                assert(r.subrange(0, q.len() + 1 as int) =~= q.push(j)) by {
                    assert(r.subrange(0, q.len() as int) == q);
                }
            }
            npath_prefix(x, hx, r, q.len() + 1);
            assert(r.subrange(0, q.len() + 1 as int) =~= q.push(j)) by {
                assert(r.subrange(0, q.len() as int) == q);
            }
            push_step(x, hx, q, j);
            assert(gone(x, hx, fr, dr, q.push(j)));
        }
    }
}

}
}
