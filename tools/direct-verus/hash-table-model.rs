//! Issue #16 unit 5, owner decision `be2bd7f` step 2: a Verus model of the
//! hash-table control array at every size, and of the table loops.
//!
//! The control array is `c: Seq<u8>` of `buckets + 16` bytes, `buckets` a power
//! of two of at least four. A byte is full (`< 0x80`), `EMPTY` (`0xff`) or
//! `DELETED` (`0x80`). The one-slot update `set_slot` writes a slot byte and
//! its mirror; its count lemmas are the statements the actual-Rust Kani
//! harnesses of step 1 and of the trial check on the product writers. The loop
//! functions below follow the control flow of the product loops (the reviewed
//! projection of step 3 pins each product body to its model function); the
//! theorems here are solver proofs about the model, at every size. Checked
//! with `--no-cheating`: no `assume`, no `external_body`.
use vstd::prelude::*;
verus! {

pub const WIDTH: usize = 16;
pub const EMPTY: u8 = 0xff;
pub const DELETED: u8 = 0x80;

pub open spec fn full(b: u8) -> bool { b < 0x80 }
pub open spec fn vacant_byte(b: u8) -> bool { b >= 0x80 }

/// The position of the mirror of slot `i` (`geometry::mirror`): the first
/// group is repeated after the last bucket; a table smaller than a group
/// repeats its buckets after the 16-byte group.
pub open spec fn mirror(i: int, buckets: int) -> int {
    if i >= 16 { i } else if buckets >= 16 { i + buckets } else { i + 16 }
}

/// Bucket counts of a live table: a power of two of at least four.
pub open spec fn shape(buckets: int) -> bool {
    4 <= buckets <= usize::MAX / 2 && (buckets as usize) & ((buckets - 1) as usize) == 0
}
proof fn shape_groups(b: usize)
    requires shape(b as int),
    ensures b < 16 ==> (b == 4 || b == 8), b >= 16 ==> b % 16 == 0,
{
    assert(b < 16 ==> (b == 4 || b == 8)) by(bit_vector) requires 4 <= b, b & ((b - 1) as usize) == 0;
    assert(b >= 16 ==> b % 16 == 0) by(bit_vector) requires b & ((b - 1) as usize) == 0;
}

pub open spec fn count(c: Seq<u8>, n: int, f: spec_fn(u8) -> bool) -> nat
    decreases n,
{
    if n <= 0 { 0 } else { count(c, n - 1, f) + if f(c[n - 1]) { 1nat } else { 0 } }
}
pub open spec fn is_full() -> spec_fn(u8) -> bool { |b: u8| b < 0x80 }
pub open spec fn is_empty() -> spec_fn(u8) -> bool { |b: u8| b == EMPTY }
pub open spec fn is_deleted() -> spec_fn(u8) -> bool { |b: u8| b == DELETED }

/// `raw::capacity_for`.
pub open spec fn capacity_for(mask: int) -> int {
    if mask < 8 { mask } else { (mask + 1) / 8 * 7 }
}

/// The byte layout: the mirror of every slot equals the slot, and the bytes of
/// a small table between its buckets and the end of the first group are EMPTY
/// padding (its mirrors follow at `16..16 + buckets`).
pub open spec fn class(b: u8) -> bool { b < 0x80 || b == EMPTY || b == DELETED }

pub open spec fn layout(c: Seq<u8>, buckets: int) -> bool {
    shape(buckets) && c.len() == buckets + 16
        && (forall|j: int| 0 <= j < buckets + 16 ==> class(#[trigger] c[j]))
        && (forall|i: int| 0 <= i < buckets ==> #[trigger] c[mirror(i, buckets)] == c[i])
        && (buckets < 16 ==> forall|j: int| buckets <= j < 16 ==> #[trigger] c[j] == EMPTY)
}

/// The counted fields of a live table.
pub open spec fn counted(c: Seq<u8>, buckets: int, len: int, growth: int) -> bool {
    len == count(c, buckets, is_full())
        && growth == capacity_for(buckets - 1) - len - count(c, buckets, is_deleted())
}

pub open spec fn table(c: Seq<u8>, buckets: int, len: int, growth: int) -> bool {
    layout(c, buckets) && counted(c, buckets, len, growth)
}

/// `RawTable::set_control`: the byte and its mirror.
pub open spec fn set_slot(c: Seq<u8>, buckets: int, i: int, v: u8) -> Seq<u8> {
    c.update(i, v).update(mirror(i, buckets), v)
}

pub open spec fn one(b: bool) -> int { if b { 1 } else { 0 } }

/// Counting below `n` after one byte at `i < n` changes.
pub proof fn count_update(c: Seq<u8>, n: int, i: int, v: u8, f: spec_fn(u8) -> bool)
    requires 0 <= i < n <= c.len(),
    ensures count(c.update(i, v), n, f) == count(c, n, f) - one(f(c[i])) + one(f(v)),
    decreases n,
{
    if n - 1 > i {
        count_update(c, n - 1, i, v, f);
    } else {
        count_same(c, c.update(i, v), n - 1, f);
    }
}
/// Counting below `n` only sees the bytes below `n`.
pub proof fn count_same(a: Seq<u8>, b: Seq<u8>, n: int, f: spec_fn(u8) -> bool)
    requires 0 <= n <= a.len(), n <= b.len(), forall|j: int| 0 <= j < n ==> a[j] == b[j],
    ensures count(a, n, f) == count(b, n, f),
    decreases n,
{
    if n > 0 { count_same(a, b, n - 1, f); }
}
pub proof fn count_bound(c: Seq<u8>, n: int, f: spec_fn(u8) -> bool)
    requires 0 <= n <= c.len(),
    ensures count(c, n, f) <= n,
    decreases n,
{
    if n > 0 { count_bound(c, n - 1, f); }
}

/// The one-slot update: the counts below `buckets` change by the classes of
/// the old and the new byte only (the mirror lies past the buckets), and the
/// layout is kept.
pub proof fn set_slot_counts(c: Seq<u8>, buckets: int, i: int, v: u8, f: spec_fn(u8) -> bool)
    requires layout(c, buckets), 0 <= i < buckets, class(v),
    ensures count(set_slot(c, buckets, i, v), buckets, f) == count(c, buckets, f) - one(f(c[i])) + one(f(v)),
        layout(set_slot(c, buckets, i, v), buckets),
        set_slot(c, buckets, i, v)[i] == v,
        forall|j: int| 0 <= j < buckets + 16 && j != i && j != mirror(i, buckets)
            ==> #[trigger] set_slot(c, buckets, i, v)[j] == c[j],
{
    let m = mirror(i, buckets);
    let d = c.update(i, v);
    count_update(c, buckets, i, v, f);
    let e = set_slot(c, buckets, i, v);
    assert(m == i || m >= buckets);
    count_same(d, e, buckets, f);
    assert forall|k: int| 0 <= k < buckets implies #[trigger] e[mirror(k, buckets)] == e[k] by {
        if k != i {
            assert(mirror(k, buckets) != i && mirror(k, buckets) != m);
        }
    }
}

/// `insert_at`: a vacant slot becomes full; `len` grows by one and `growth`
/// shrinks by one exactly when the old byte was EMPTY (Kani, trial part 1).
pub proof fn insert_keeps_table(c: Seq<u8>, buckets: int, len: int, growth: int, i: int, tag: u8)
    requires table(c, buckets, len, growth), 0 <= i < buckets, vacant_byte(c[i]), c[i] == EMPTY || c[i] == DELETED, full(tag),
    ensures table(set_slot(c, buckets, i, tag), buckets, len + 1, growth - one(c[i] == EMPTY)),
{
    set_slot_counts(c, buckets, i, tag, is_full());
    set_slot_counts(c, buckets, i, tag, is_deleted());
}

/// `erase`: a full slot becomes EMPTY or DELETED; `len` shrinks by one and
/// `growth` grows by one exactly when the new byte is EMPTY.
pub proof fn erase_keeps_table(c: Seq<u8>, buckets: int, len: int, growth: int, i: int, v: u8)
    requires table(c, buckets, len, growth), 0 <= i < buckets, full(c[i]), v == EMPTY || v == DELETED,
    ensures table(set_slot(c, buckets, i, v), buckets, len - 1, growth + one(v == EMPTY)),
{
    set_slot_counts(c, buckets, i, v, is_full());
    set_slot_counts(c, buckets, i, v, is_deleted());
}

/// The iterator and `Clear::run` retire step: a full slot becomes EMPTY and
/// `len` shrinks by one together (Kani, step 1); `growth` is not maintained
/// while a table is being emptied.
pub proof fn retire_keeps_len(c: Seq<u8>, buckets: int, len: int, i: int)
    requires layout(c, buckets), len == count(c, buckets, is_full()), 0 <= i < buckets, full(c[i]),
    ensures layout(set_slot(c, buckets, i, EMPTY), buckets),
        len - 1 == count(set_slot(c, buckets, i, EMPTY), buckets, is_full()),
{
    set_slot_counts(c, buckets, i, EMPTY, is_full());
}

// ---- Group lanes. A group read is 16 bytes at `pos`; lane `j` of the
// returned mask is the byte `pos + j`. The product `group` functions are
// checked against the bytes by the actual-Rust Kani harness
// `group_masks_all_bytes`; here they are model loops with the same meaning.

pub open spec fn lane(bits: u16, j: int) -> bool {
    0 <= j < 16 && ((bits >> (j as u16)) & 1u16) == 1u16
}
/// The number of lanes of `bits` below `n`.
pub open spec fn pc(bits: u16, n: int) -> nat
    decreases n,
{
    if n <= 0 { 0 } else { pc(bits, n - 1) + if lane(bits, n - 1) { 1nat } else { 0 } }
}

proof fn lane_set_bv(bits: u16, j: u16, k: u16)
    requires j < 16, k < 16,
    ensures ((bits | (1u16 << j)) >> k) & 1u16 == (if k == j { 1u16 } else { (bits >> k) & 1u16 }),
{
    assert(((bits | (1u16 << j)) >> k) & 1u16 == (if k == j { 1u16 } else { (bits >> k) & 1u16 })) by(bit_vector)
        requires j < 16, k < 16;
}
proof fn lane_clear_bv(bits: u16, r: u16, k: u16)
    requires r < 16, k < 16,
    ensures ((bits & !(1u16 << r)) >> k) & 1u16 == (if k == r { 0u16 } else { (bits >> k) & 1u16 }),
{
    assert(((bits & !(1u16 << r)) >> k) & 1u16 == (if k == r { 0u16 } else { (bits >> k) & 1u16 })) by(bit_vector)
        requires r < 16, k < 16;
}
proof fn lane_zero_bv(k: u16)
    requires k < 16,
    ensures (0u16 >> k) & 1u16 == 0u16,
{
    assert((0u16 >> k) & 1u16 == 0u16) by(bit_vector) requires k < 16;
}
proof fn low_step_bv(bits: u16, r: u32)
    requires r < 16, (bits as u32) & (((1u32 << r) - 1) as u32) == 0, (bits >> (r as u16)) & 1u16 == 0u16,
    ensures (bits as u32) & (((1u32 << ((r + 1) as u32)) - 1) as u32) == 0,
{
    assert((bits as u32) & (((1u32 << ((r + 1) as u32)) - 1) as u32) == 0) by(bit_vector)
        requires r < 16, (bits as u32) & (((1u32 << r) - 1) as u32) == 0, (bits >> (r as u16)) & 1u16 == 0u16;
}
proof fn low_lane_bv(bits: u16, r: u32, k: u16)
    requires r <= 16, (k as u32) < r, (bits as u32) & (((1u32 << r) - 1) as u32) == 0,
    ensures (bits >> k) & 1u16 == 0u16,
{
    assert((bits >> k) & 1u16 == 0u16) by(bit_vector)
        requires r <= 16, (k as u32) < r, (bits as u32) & (((1u32 << r) - 1) as u32) == 0;
}
proof fn low_all_bv(bits: u16)
    requires (bits as u32) & (((1u32 << 16u32) - 1) as u32) == 0,
    ensures bits == 0,
{
    assert(bits == 0) by(bit_vector) requires (bits as u32) & (((1u32 << 16u32) - 1) as u32) == 0;
}
proof fn low_zero_bv(bits: u16)
    ensures (bits as u32) & (((1u32 << 0u32) - 1) as u32) == 0,
{
    assert((bits as u32) & (((1u32 << 0u32) - 1) as u32) == 0) by(bit_vector);
}

/// Lanes of `bits` exactly where `p(c[pos + j])`.
pub open spec fn lanes_are(bits: u16, c: Seq<u8>, pos: int, p: spec_fn(u8) -> bool) -> bool {
    forall|j: int| 0 <= j < 16 ==> (#[trigger] lane(bits, j) <==> p(c[pos + j]))
}

/// One group read: the lanes whose byte satisfies `p` (`!group::vacant`
/// with `is_full`, `group::matching` with `== tag`).
fn read_group(c: &Vec<u8>, pos: usize, Ghost(p): Ghost<spec_fn(u8) -> bool>, tag: u8, full_lanes: bool) -> (bits: u16)
    requires pos + 16 <= c@.len(),
        full_lanes ==> p == is_full(),
        !full_lanes ==> p == (|b: u8| b == tag),
    ensures lanes_are(bits, c@, pos as int, p),
{
    let n = c.len();
    let mut bits = 0u16;
    let mut j = 0u16;
    proof { assert forall|k: int| 0 <= k < 16 implies !lane(bits, k) by { lane_zero_bv(k as u16); } }
    while j < 16
        invariant j <= 16, pos + 16 <= n, n == c@.len(),
            full_lanes ==> p == is_full(),
            !full_lanes ==> p == (|b: u8| b == tag),
            forall|k: int| 0 <= k < j ==> (lane(bits, k) <==> p(c@[pos + k])),
            forall|k: int| j <= k < 16 ==> !lane(bits, k),
        decreases 16 - j,
    {
        let b = c[pos + j as usize];
        let hit = if full_lanes { b < 0x80 } else { b == tag };
        if hit {
            let old = bits;
            bits = bits | (1u16 << j);
            proof {
                assert forall|k: int| 0 <= k < 16 implies (lane(bits, k) <==> (k == j || lane(old, k))) by {
                    lane_set_bv(old, j, k as u16);
                }
            }
        }
        j = j + 1;
    }
    bits
}

/// `group::first`: the lowest lane of a nonzero mask.
fn first(bits: u16) -> (r: u16)
    requires bits != 0,
    ensures r < 16, lane(bits, r as int), forall|k: int| 0 <= k < r ==> !lane(bits, k),
{
    let mut r = 0u32;
    proof { low_zero_bv(bits); }
    while r < 16 && (bits >> (r as u16)) & 1u16 == 0u16
        invariant r <= 16, bits != 0, (bits as u32) & (((1u32 << r) - 1) as u32) == 0,
        decreases 16 - r,
    {
        proof { low_step_bv(bits, r); }
        r = r + 1;
    }
    proof {
        if r == 16 { low_all_bv(bits); }
        let x = bits >> (r as u16);
        assert(x & 1u16 != 0u16 ==> x & 1u16 == 1u16) by(bit_vector);
        assert(lane(bits, r as int));
        assert forall|k: int| 0 <= k < r implies !lane(bits, k) by { low_lane_bv(bits, r, k as u16); }
    }
    r as u16
}

/// `group::clear_first` at lane `r` (its lowest lane).
fn clear(bits: u16, r: u16) -> (out: u16)
    requires r < 16,
    ensures forall|k: int| 0 <= k < 16 ==> (#[trigger] lane(out, k) <==> (lane(bits, k) && k != r)),
{
    let out = bits & !(1u16 << r);
    proof { assert forall|k: int| 0 <= k < 16 implies (#[trigger] lane(out, k) <==> (lane(bits, k) && k != r)) by {
        lane_clear_bv(bits, r, k as u16);
    } }
    out
}

/// The lanes of a group read count the bytes of the group.
proof fn pc_counts(bits: u16, c: Seq<u8>, pos: int, n: int, p: spec_fn(u8) -> bool)
    requires lanes_are(bits, c, pos, p), 0 <= pos, 0 <= n <= 16, pos + 16 <= c.len(),
    ensures pc(bits, n) == count(c, pos + n, p) - count(c, pos, p),
    decreases n,
{
    if n > 0 {
        pc_counts(bits, c, pos, n - 1, p);
        assert(lane(bits, n - 1) <==> p(c[pos + n - 1]));
    }
}
/// Clearing a set lane removes one.
proof fn pc_clear(bits: u16, out: u16, r: int, n: int)
    requires 0 <= r < 16, lane(bits, r), 0 <= n <= 16,
        forall|k: int| 0 <= k < 16 ==> (#[trigger] lane(out, k) <==> (lane(bits, k) && k != r)),
    ensures pc(out, n) == pc(bits, n) - (if r < n { 1int } else { 0 }),
    decreases n,
{
    if n > 0 { pc_clear(bits, out, r, n - 1); }
}
proof fn pc_bound(bits: u16, n: int)
    requires 0 <= n,
    ensures pc(bits, n) <= n,
    decreases n,
{
    if n > 0 { pc_bound(bits, n - 1); }
}
proof fn pc_zero(bits: u16, n: int)
    requires 0 <= n <= 16, forall|k: int| 0 <= k < 16 ==> !lane(bits, k),
    ensures pc(bits, n) == 0,
    decreases n,
{
    if n > 0 { pc_zero(bits, n - 1); }
}
proof fn pc_nonzero(bits: u16, n: int)
    requires 0 <= n <= 16, pc(bits, n) > 0,
    ensures exists|k: int| 0 <= k < n && lane(bits, k),
    decreases n,
{
    if !lane(bits, n - 1) { pc_nonzero(bits, n - 1); }
}

// ---- Scan (`iter::Scan`): `fill_group`, `take_cached`, `next`,
// `fold_indices`. A scan visits each full slot once, in increasing order.

/// The scanned bytes end at the buckets, or at the end of the first group of
/// a table smaller than a group (its padding is EMPTY).
pub open spec fn upper(buckets: int) -> int { if buckets < 16 { 16 } else { buckets } }

proof fn padding_not_full(c: Seq<u8>, buckets: int, n: int)
    requires layout(c, buckets), buckets < 16, buckets <= n <= 16,
    ensures count(c, n, is_full()) == count(c, buckets, is_full()),
    decreases n,
{
    if n > buckets {
        padding_not_full(c, buckets, n - 1);
        assert(c[n - 1] == EMPTY);
    }
}
proof fn count_mono(c: Seq<u8>, a: int, b: int, f: spec_fn(u8) -> bool)
    requires 0 <= a <= b <= c.len(),
    ensures count(c, a, f) <= count(c, b, f),
    decreases b - a,
{
    if b > a { count_mono(c, a, b - 1, f); }
}

pub struct ScanState { pub group: usize, pub bits: u16, pub remaining: usize }

/// The scanner frontier: the cached lanes are full slots below the buckets
/// at or after `lo`; later groups start at or after `lo`; `remaining` counts
/// the cached lanes and the full slots of the later groups.
pub open spec fn frontier(c: Seq<u8>, buckets: int, s: ScanState, lo: int) -> bool {
    s.group as int % 16 == 0 && s.group <= upper(buckets) && s.group >= lo
        && (s.group == 0 ==> s.bits == 0)
        && (forall|j: int| 0 <= j < 16 && #[trigger] lane(s.bits, j) ==>
                full(c[s.group - 16 + j]) && lo <= s.group - 16 + j < buckets)
        && s.remaining == pc(s.bits, 16) + count(c, upper(buckets), is_full()) - count(c, s.group as int, is_full())
}

/// `Scan::new`: group 0, no cached lanes, `remaining = len`.
pub proof fn scan_new(c: Seq<u8>, buckets: int, len: int)
    requires layout(c, buckets), len == count(c, buckets, is_full()),
    ensures frontier(c, buckets, ScanState { group: 0, bits: 0, remaining: len as usize }, 0),
{
    if buckets < 16 { padding_not_full(c, buckets, 16); }
    let z = 0u16;
    assert forall|k: int| 0 <= k < 16 implies !lane(z, k) by { lane_zero_bv(k as u16); }
    pc_zero(z, 16);
    count_bound(c, buckets, is_full());
    assert(count(c, buckets, is_full()) <= buckets);
    assert(buckets <= usize::MAX / 2);
    assert(0 <= len <= usize::MAX);
}

/// `Scan::fill_group` with `remaining > 0`: it finds cached lanes (the
/// `remaining = 0; return false` branch is unreachable).
fn fill_group(c: &Vec<u8>, buckets: usize, s: &mut ScanState, Ghost(lo): Ghost<int>) -> (found: bool)
    requires layout(c@, buckets as int), frontier(c@, buckets as int, *old(s), lo), old(s).remaining > 0,
    ensures found, frontier(c@, buckets as int, *final(s), lo), final(s).bits != 0, final(s).remaining == old(s).remaining,
{
    let mask = buckets - 1;
    while s.bits == 0
        invariant layout(c@, buckets as int), frontier(c@, buckets as int, *s, lo), s.remaining == old(s).remaining,
            s.remaining > 0, mask == buckets - 1,
        decreases upper(buckets as int) - s.group,
    {
        proof {
            assert forall|k: int| 0 <= k < 16 implies !lane(s.bits, k) by { lane_zero_bv(k as u16); }
            pc_zero(s.bits, 16);
        }
        if s.group > mask {
            proof {
                if buckets < 16 { padding_not_full(c@, buckets as int, 16); }
                assert(s.group as int == upper(buckets as int));
                assert(false);
            }
            s.remaining = 0;
            return false;
        }
        let g = s.group;
        proof {
            shape_groups(buckets);
            if buckets < 16 { assert(g == 0); } else { assert(g + 16 <= buckets); }
        }
        let bits = read_group(c, g, Ghost(is_full()), 0, true);
        proof {
            pc_counts(bits, c@, g as int, 16, is_full());
            if buckets < 16 { padding_not_full(c@, buckets as int, 16); }
            assert forall|j: int| 0 <= j < 16 && #[trigger] lane(bits, j) implies
                full(c@[g + j]) && lo <= g + j < buckets by {
                if buckets < 16 && g + j >= buckets { assert(c@[g + j] == EMPTY); }
            }
        }
        s.bits = bits;
        s.group = g + 16;
    }
    true
}

/// `Scan::take_cached`: the lowest cached lane, cleared.
fn take_cached(c: &Vec<u8>, buckets: usize, s: &mut ScanState, Ghost(lo): Ghost<int>) -> (i: usize)
    requires layout(c@, buckets as int), frontier(c@, buckets as int, *old(s), lo), old(s).bits != 0,
    ensures lo <= i < buckets, full(c@[i as int]), frontier(c@, buckets as int, *final(s), i + 1),
        final(s).remaining == old(s).remaining - 1, final(s).group == old(s).group,
{
    let r = first(s.bits);
    let i = s.group - 16 + r as usize;
    let out = clear(s.bits, r);
    proof {
        pc_clear(s.bits, out, r as int, 16);
        count_mono(c@, s.group as int, upper(buckets as int), is_full());
    }
    s.bits = out;
    s.remaining = s.remaining - 1;
    i
}

/// `Scan::next`.
fn scan_next(c: &Vec<u8>, buckets: usize, s: &mut ScanState, Ghost(lo): Ghost<int>) -> (r: Option<usize>)
    requires layout(c@, buckets as int), frontier(c@, buckets as int, *old(s), lo),
    ensures match r {
        Some(i) => lo <= i < buckets && full(c@[i as int]) && frontier(c@, buckets as int, *final(s), i + 1)
            && final(s).remaining == old(s).remaining - 1,
        None => old(s).remaining == 0 && *final(s) == *old(s),
    },
{
    if s.remaining == 0 {
        return None;
    }
    if !fill_group(c, buckets, s, Ghost(lo)) {
        return None;
    }
    Some(take_cached(c, buckets, s, Ghost(lo)))
}

pub open spec fn increasing(v: Seq<int>) -> bool {
    forall|a: int, b: int| 0 <= a < b < v.len() ==> v[a] < v[b]
}

/// `Scan::fold_indices`: the callback sees exactly `remaining` slots, each
/// full, below the buckets, in strictly increasing order.
fn fold_indices(c: &Vec<u8>, buckets: usize, s: &mut ScanState) -> (visits: Ghost<Seq<int>>)
    requires layout(c@, buckets as int), frontier(c@, buckets as int, *old(s), 0),
    ensures visits@.len() == old(s).remaining, increasing(visits@), final(s).remaining == 0,
        forall|k: int| 0 <= k < visits@.len() ==> 0 <= #[trigger] visits@[k] < buckets && full(c@[visits@[k]]),
{
    let ghost mut seen: Seq<int> = Seq::empty();
    let ghost mut lo: int = 0;
    while s.remaining > 0
        invariant layout(c@, buckets as int), frontier(c@, buckets as int, *s, lo),
            seen.len() + s.remaining == old(s).remaining, increasing(seen),
            forall|k: int| 0 <= k < seen.len() ==> 0 <= #[trigger] seen[k] < lo && seen[k] < buckets && full(c@[seen[k]]),
            lo >= 0,
        ensures s.remaining == 0,
        decreases s.remaining,
    {
        let ghost start = s.remaining;
        if !fill_group(c, buckets, s, Ghost(lo)) {
            break;
        }
        while s.bits != 0
            invariant layout(c@, buckets as int), frontier(c@, buckets as int, *s, lo),
                seen.len() + s.remaining == old(s).remaining, increasing(seen),
                s.remaining < start || s.bits != 0, s.remaining <= start,
                forall|k: int| 0 <= k < seen.len() ==> 0 <= #[trigger] seen[k] < lo && seen[k] < buckets && full(c@[seen[k]]),
                lo >= 0,
            decreases pc(s.bits, 16),
        {
            let ghost before = pc(s.bits, 16);
            let i = take_cached(c, buckets, s, Ghost(lo));
            proof {
                pc_bound(s.bits, 16);
                seen = seen.push(i as int);
                lo = i + 1;
            }
        }
    }
    Ghost(seen)
}

// ---- `RawTable::set_control` and `Clear::run`.

/// `RawTable::set_control` (`geometry::mirror` for the second byte).
fn set_control(c: &mut Vec<u8>, buckets: usize, i: usize, v: u8)
    requires layout(old(c)@, buckets as int), i < buckets, class(v),
    ensures final(c)@ == set_slot(old(c)@, buckets as int, i as int, v), layout(final(c)@, buckets as int),
{
    proof { set_slot_counts(old(c)@, buckets as int, i as int, v, is_full()); }
    let m = if i >= 16 { i } else if buckets >= 16 { i + buckets } else { i + 16 };
    c.set(i, v);
    c.set(m, v);
}

pub open spec fn not_before(c: Seq<u8>, n: int, p: spec_fn(u8) -> bool) -> bool {
    forall|j: int| 0 <= j < n ==> !p(#[trigger] c[j])
}
proof fn count_none(c: Seq<u8>, n: int, p: spec_fn(u8) -> bool)
    requires 0 <= n <= c.len(), not_before(c, n, p),
    ensures count(c, n, p) == 0,
    decreases n,
{
    if n > 0 { count_none(c, n - 1, p); }
}
proof fn count_all_empty(c: Seq<u8>, n: int)
    requires 0 <= n <= c.len(), forall|j: int| 0 <= j < c.len() ==> c[j] == EMPTY,
    ensures count(c, n, is_full()) == 0, count(c, n, is_deleted()) == 0,
    decreases n,
{
    if n > 0 { count_all_empty(c, n - 1); }
}

/// `Clear::run`. Without `pending` (map, drain and owner drops): every full
/// slot is retired once, in increasing order, then every byte is EMPTY and
/// the table is empty. With `pending` (the guard of `rehash`): every DELETED
/// slot (a pending pair) is retired, and the table is valid with the other
/// pairs. The start `index` may be any group base below which no slot is
/// retired-pending, which also covers a run resumed after an unwind.
fn clear_run(c: &mut Vec<u8>, buckets: usize, len: &mut usize, growth: &mut usize, index: &mut usize, pending: bool)
    -> (retired: Ghost<Seq<int>>)
    requires layout(old(c)@, buckets as int),
        !pending ==> *old(index) as int % 16 == 0 && *old(index) <= upper(buckets as int)
            && *old(len) == count(old(c)@, buckets as int, is_full()) && not_before(old(c)@, *old(index) as int, is_full()),
        pending ==> *old(index) <= buckets
            && *old(len) == count(old(c)@, buckets as int, is_full()) + count(old(c)@, buckets as int, is_deleted())
            && not_before(old(c)@, *old(index) as int, is_deleted()),
        capacity_for(buckets - 1) >= *old(len) - (if pending { count(old(c)@, buckets as int, is_deleted()) as int } else { 0 }),
    ensures table(final(c)@, buckets as int, *final(len) as int, *final(growth) as int), increasing(retired@),
        forall|k: int| 0 <= k < retired@.len() ==> 0 <= #[trigger] retired@[k] < buckets
            && (if pending { old(c)@[retired@[k]] == DELETED } else { full(old(c)@[retired@[k]]) }),
        !pending ==> *final(len) == 0 && forall|j: int| 0 <= j < buckets + 16 ==> #[trigger] final(c)@[j] == EMPTY,
{
    let ghost mut seen: Seq<int> = Seq::empty();
    let ghost mut lo: int = 0;
    let ghost c0 = c@;
    proof { count_bound(c@, buckets as int, is_full()); count_bound(c@, buckets as int, is_deleted()); }
    while !pending && *index < buckets
        invariant layout(c@, buckets as int),
            !pending ==> *index as int % 16 == 0 && *index <= upper(buckets as int)
                && *len == count(c@, buckets as int, is_full()) && not_before(c@, *index as int, is_full())
                && lo <= *index,
            pending ==> c@ == c0 && seen.len() == 0 && *index == *old(index) && *len == *old(len),
            increasing(seen), lo >= 0,
            forall|k: int| 0 <= k < seen.len() ==> 0 <= #[trigger] seen[k] < lo && seen[k] < buckets && full(c0[seen[k]]),
            forall|j: int| *index <= j < buckets + 16 ==> #[trigger] c@[j] == c0[j] || j >= buckets,
        decreases upper(buckets as int) - *index,
    {
        let base = *index;
        proof { shape_groups(buckets); if buckets < 16 { assert(base == 0); } else { assert(base + 16 <= buckets); } }
        let mut bits = read_group(c, base, Ghost(is_full()), 0, true);
        while bits != 0
            invariant layout(c@, buckets as int), base == *index, base as int % 16 == 0, base < buckets,
                base + 16 <= upper(buckets as int), lanes_are(bits, c@, base as int, is_full()),
                *len == count(c@, buckets as int, is_full()), not_before(c@, base as int, is_full()),
                increasing(seen), lo <= base + 16, lo >= 0,
                forall|j: int| 0 <= j < 16 && base + j < lo ==> !full(#[trigger] c@[base + j]),
                forall|k: int| 0 <= k < seen.len() ==> 0 <= #[trigger] seen[k] < lo && seen[k] < buckets && full(c0[seen[k]]),
                forall|j: int| base <= j < buckets + 16 ==> #[trigger] c@[j] == c0[j] || (j < lo) || j >= buckets,
                seen.len() == 0 || lo <= base + 16,
            decreases pc(bits, 16),
        {
            let r = first(bits);
            let i = base + r as usize;
            let out = clear(bits, r);
            proof {
                pc_clear(bits, out, r as int, 16);
                if buckets < 16 && i >= buckets { assert(c@[i as int] == EMPTY); }
                assert(full(c@[i as int]));
                assert(i < buckets);
                assert forall|j: int| 0 <= j < r implies !full(#[trigger] c@[base + j]) by {
                    assert(!lane(bits, j));
                }
                retire_keeps_len(c@, buckets as int, *len as int, i as int);
                set_slot_counts(c@, buckets as int, i as int, EMPTY, is_full());
                count_bound(c@, buckets as int, is_full());
            }
            bits = out;
            set_control(c, buckets, i, EMPTY);
            *len = *len - 1;
            proof {
                assert(c@[i as int] == EMPTY);
                assert forall|j: int| 0 <= j < 16 implies (#[trigger] lane(bits, j) <==> full(c@[base + j])) by {
                    if base + j != i as int { assert(c@[base + j] == old(c)@[base + j] || true); }
                }
                seen = seen.push(i as int);
                lo = i + 1;
            }
        }
        proof {
            assert forall|j: int| 0 <= j < base + 16 implies !full(#[trigger] c@[j]) by {
                if j >= base { assert(!lane(bits, j - base)) by { lane_zero_bv((j - base) as u16); } }
            }
            if lo < base + 16 { lo = base + 16; }
        }
        *index = base + 16;
    }
    while *index < buckets
        invariant layout(c@, buckets as int), *index <= buckets || (!pending && *index <= upper(buckets as int)),
            !pending ==> *len == count(c@, buckets as int, is_full()) && not_before(c@, *index as int, is_full()),
            pending ==> *len == count(c@, buckets as int, is_full()) + count(c@, buckets as int, is_deleted())
                && not_before(c@, *index as int, is_deleted())
                && *len - count(c@, buckets as int, is_deleted()) == *old(len) - count(c0, buckets as int, is_deleted()),
            !pending ==> *index >= buckets,
            increasing(seen), lo <= *index || seen.len() == 0, lo >= 0,
            forall|k: int| 0 <= k < seen.len() ==> 0 <= #[trigger] seen[k] < lo && seen[k] < buckets
                && (if pending { c0[seen[k]] == DELETED } else { full(c0[seen[k]]) }),
            forall|j: int| *index <= j < buckets ==> #[trigger] c@[j] == c0[j],
        decreases buckets - *index,
    {
        let i = *index;
        *index = i + 1;
        let b = c[i];
        if pending && b == DELETED {
            proof {
                set_slot_counts(c@, buckets as int, i as int, EMPTY, is_full());
                set_slot_counts(c@, buckets as int, i as int, EMPTY, is_deleted());
                count_bound(c@, buckets as int, is_deleted());
            }
            set_control(c, buckets, i, EMPTY);
            *len = *len - 1;
            proof { seen = seen.push(i as int); lo = i + 1; }
        }
    }
    if pending {
        proof {
            count_none(c@, buckets as int, is_deleted());
            count_bound(c@, buckets as int, is_full());
        }
        proof { assert(layout(c@, buckets as int)); }
        *growth = (if buckets - 1 < 8 { buckets - 1 } else { buckets / 8 * 7 }) - *len;
    } else {
        proof { count_none(c@, buckets as int, is_full()); }
        let n = buckets + 16;
        let mut k = 0;
        while k < n
            invariant n == buckets + 16, n == c@.len(), k <= n, shape(buckets as int),
                forall|j: int| 0 <= j < k ==> #[trigger] c@[j] == EMPTY,
            decreases n - k,
        {
            c.set(k, EMPTY);
            k = k + 1;
        }
        proof {
            count_all_empty(c@, buckets as int);
            assert forall|i: int| 0 <= i < buckets implies #[trigger] c@[mirror(i, buckets as int)] == c@[i] by {
                assert(0 <= mirror(i, buckets as int) < n);
            }
            assert(layout(c@, buckets as int));
        }
        *growth = if buckets - 1 < 8 { buckets - 1 } else { buckets / 8 * 7 };
    }
    proof {
        assert(layout(c@, buckets as int));
        assert(*len as int == count(c@, buckets as int, is_full()));
        assert(*growth as int == capacity_for(buckets - 1) - *len - count(c@, buckets as int, is_deleted()));
    }
    Ghost(seen)
}

// ---- Probing: `find`, `find_insert`, `vacant`.

/// A table of all EMPTY bytes satisfies `table` (the invariant is not vacuous).
pub proof fn empty_table_exists(b: int)
    requires shape(b),
    ensures table(Seq::new((b + 16) as nat, |j: int| EMPTY), b, 0, capacity_for(b - 1)),
{
    let c = Seq::new((b + 16) as nat, |j: int| EMPTY);
    assert forall|i: int| 0 <= i < b implies #[trigger] c[mirror(i, b)] == c[i] by {
        assert(0 <= mirror(i, b) < b + 16);
    }
    count_all_empty(c, b);
}

/// Lanes of the vacant bytes (`group::vacant`, `Vacancy`, `first_vacant`).
fn read_vacant(c: &Vec<u8>, pos: usize) -> (bits: u16)
    requires pos + 16 <= c@.len(),
    ensures lanes_are(bits, c@, pos as int, |b: u8| b >= 0x80),
{
    let n = c.len();
    let mut bits = 0u16;
    let mut j = 0u16;
    proof { assert forall|k: int| 0 <= k < 16 implies !lane(bits, k) by { lane_zero_bv(k as u16); } }
    while j < 16
        invariant j <= 16, pos + 16 <= n, n == c@.len(),
            forall|k: int| 0 <= k < j ==> (lane(bits, k) <==> c@[pos + k] >= 0x80),
            forall|k: int| j <= k < 16 ==> !lane(bits, k),
        decreases 16 - j,
    {
        if c[pos + j as usize] >= 0x80 {
            let old = bits;
            bits = bits | (1u16 << j);
            proof {
                assert forall|k: int| 0 <= k < 16 implies (lane(bits, k) <==> (k == j || lane(old, k))) by {
                    lane_set_bv(old, j, k as u16);
                }
            }
        }
        j = j + 1;
    }
    bits
}

proof fn mask_low_bv(x: usize, b: usize)
    requires b & ((b - 1) as usize) == 0, 4 <= b, x < b,
    ensures x & ((b - 1) as usize) == x,
{
    assert(x & ((b - 1) as usize) == x) by(bit_vector) requires b & ((b - 1) as usize) == 0, 4 <= b, x < b;
}
proof fn mask_high_bv(x: usize, b: usize)
    requires b & ((b - 1) as usize) == 0, 4 <= b, b <= x, x - b < b,
    ensures x & ((b - 1) as usize) == (x - b) as usize,
{
    assert(x & ((b - 1) as usize) == (x - b) as usize) by(bit_vector)
        requires b & ((b - 1) as usize) == 0, 4 <= b, b <= x, x - b < b;
}
proof fn mask_bound_bv(x: usize, m: usize)
    ensures x & m <= m,
{
    assert(x & m <= m) by(bit_vector);
}

/// A group read at `pos <= mask` sees, at lane `j`, the slot
/// `(pos + j) & mask`, except the EMPTY padding of a small table.
proof fn wrap_lane(c: Seq<u8>, b: usize, pos: usize, j: int)
    requires layout(c, b as int), pos < b, 0 <= j < 16,
    ensures ((pos + j) as usize) & ((b - 1) as usize) < b,
        (b >= 16 || pos + j < b || pos + j >= 16) ==> c[pos + j] == c[(((pos + j) as usize) & ((b - 1) as usize)) as int],
        (b < 16 && b <= pos + j < 16) ==> c[pos + j] == EMPTY,
{
    let x = (pos + j) as usize;
    shape_groups(b);
    mask_bound_bv(x, (b - 1) as usize);
    if x < b {
        mask_low_bv(x, b);
    } else if b >= 16 {
        mask_high_bv(x, b);
        assert(mirror(x - b, b as int) == x);
    } else if x >= 16 {
        let y = (x - 16) as usize;
        assert(y < b);
        mask_low_bv(y, b);
        assert(x & ((b - 1) as usize) == y) by(bit_vector)
            requires (b == 4 || b == 8), x >= 16, y == x - 16, y < b;
        assert(mirror(y as int, b as int) == x);
    }
}

pub open spec fn tag_of(hash: u64) -> u8 { (hash >> 57u64) as u8 }

/// `raw::tag`.
fn tag(hash: u64) -> (t: u8)
    ensures t == tag_of(hash), full(t),
{
    assert((hash >> 57u64) < 0x80) by(bit_vector);
    (hash >> 57u64) as u8
}

/// The `equal` callback: any sequence of answers.
fn pick(o: &Vec<bool>, k: usize) -> bool {
    if k < o.len() { o[k] } else { false }
}

/// `RawTable::groups`.
fn groups(mask: usize) -> (g: usize)
    ensures g >= 1, g == mask / 16 + 1,
{
    if mask < 16 { 1 } else { mask / 16 + 1 }
}

/// `geometry::probe_next`: the next group position stays within the mask.
fn probe_next(pos: usize, stride: usize, mask: usize) -> (out: (usize, usize))
    requires stride <= usize::MAX - 16,
    ensures out.0 <= mask, out.1 == stride + 16,
{
    let stride = stride + 16;
    let next = pos.wrapping_add(stride) & mask;
    proof { mask_bound_bv(pos.wrapping_add(stride), mask); }
    (next, stride)
}

/// `RawTable::find`: a returned slot is below the buckets and holds the tag.
fn find(c: &Vec<u8>, b: usize, len: usize, hash: u64, o: &Vec<bool>) -> (r: Option<usize>)
    requires layout(c@, b as int),
    ensures r matches Some(i) ==> i < b && c@[i as int] == tag_of(hash),
{
    if len == 0 {
        return None;
    }
    let mask = b - 1;
    let t = tag(hash);
    let mut pos = (hash as usize) & mask;
    proof { mask_bound_bv(hash as usize, mask); }
    let mut stride = 0usize;
    let mut groups = groups(mask);
    let mut k = 0usize;
    while groups > 0
        invariant layout(c@, b as int), mask == b - 1, pos <= mask, full(t), t == tag_of(hash),
            stride <= 16 * (mask / 16 + 1 - groups), groups <= mask / 16 + 1,
        decreases groups,
    {
        let mut bits = read_group(c, pos, Ghost(|x: u8| x == t), t, false);
        while bits != 0
            invariant layout(c@, b as int), mask == b - 1, pos <= mask, full(t), t == tag_of(hash),
                forall|j: int| 0 <= j < 16 ==> (#[trigger] lane(bits, j) ==> c@[pos + j] == t),
            decreases pc(bits, 16),
        {
            let r = first(bits);
            let index = (pos + r as usize) & mask;
            proof {
                wrap_lane(c@, b, pos, r as int);
                if b < 16 && b <= pos + r && pos + r < 16 { assert(c@[pos + r] == EMPTY); }
            }
            if pick(o, k) {
                return Some(index);
            }
            k = if k < usize::MAX { k + 1 } else { k };
            let out = clear(bits, r);
            proof { pc_clear(bits, out, r as int, 16); }
            bits = out;
        }
        let empty = read_group(c, pos, Ghost(|x: u8| x == EMPTY), EMPTY, false);
        if empty != 0 {
            return None;
        }
        groups = groups - 1;
        if groups != 0 {
            let next = probe_next(pos, stride, mask);
            pos = next.0;
            stride = next.1;
        }
    }
    None
}

pub enum InsertSlot { Occupied(usize), Vacant(usize) }

/// `RawTable::find_insert`: an occupied answer holds the tag; a vacant
/// answer is a vacant slot below the buckets.
fn find_insert(c: &Vec<u8>, b: usize, hash: u64, o: &Vec<bool>) -> (r: Option<InsertSlot>)
    requires layout(c@, b as int),
    ensures match r {
        Some(InsertSlot::Occupied(i)) => i < b && c@[i as int] == tag_of(hash),
        Some(InsertSlot::Vacant(i)) => i < b && c@[i as int] >= 0x80,
        None => true,
    },
{
    let mask = b - 1;
    let t = tag(hash);
    let mut pos = (hash as usize) & mask;
    proof { mask_bound_bv(hash as usize, mask); }
    let mut stride = 0usize;
    let mut vacant: Option<usize> = None;
    let mut k = 0usize;
    loop
        invariant layout(c@, b as int), mask == b - 1, pos <= mask, full(t), t == tag_of(hash),
            stride <= mask, vacant matches Some(v) ==> v < b && c@[v as int] >= 0x80,
        decreases mask - stride,
    {
        let mut bits = read_group(c, pos, Ghost(|x: u8| x == t), t, false);
        while bits != 0
            invariant layout(c@, b as int), mask == b - 1, pos <= mask, full(t), t == tag_of(hash),
                forall|j: int| 0 <= j < 16 ==> (#[trigger] lane(bits, j) ==> c@[pos + j] == t),
            decreases pc(bits, 16),
        {
            let r = first(bits);
            let index = (pos + r as usize) & mask;
            proof {
                wrap_lane(c@, b, pos, r as int);
                if b < 16 && b <= pos + r && pos + r < 16 { assert(c@[pos + r] == EMPTY); }
            }
            if pick(o, k) {
                return Some(InsertSlot::Occupied(index));
            }
            k = if k < usize::MAX { k + 1 } else { k };
            let out = clear(bits, r);
            proof { pc_clear(bits, out, r as int, 16); }
            bits = out;
        }
        if vacant.is_none() {
            let slots = read_vacant(c, pos);
            if slots != 0 {
                let lane_index = first(slots);
                let index = (pos + lane_index as usize) & mask;
                proof { wrap_lane(c@, b, pos, lane_index as int); }
                let byte = c[index];
                if byte & 0x80 != 0 {
                    proof { assert(byte & 0x80 != 0 ==> byte >= 0x80) by(bit_vector); }
                    vacant = Some(index);
                } else {
                    // Only a table smaller than a group reaches here: otherwise
                    // the lane byte is the slot byte (`wrap_lane`).
                    proof {
                        assert(lane(slots, lane_index as int));
                        assert(c@[pos + lane_index] >= 0x80);
                        assert(byte & 0x80 == 0 ==> byte < 0x80) by(bit_vector);
                        if b >= 16 { assert(c@[pos + lane_index] == c@[index as int]); }
                        assert(b < 16);
                    }
                    let first_group = read_vacant(c, 0);
                    let index = if first_group != 0 { first(first_group) as usize } else { 16 };
                    proof { if first_group != 0 { assert(lane(first_group, index as int)); } }
                    if index < b {
                        proof { assert(first_group != 0); assert(c@[0 + index] >= 0x80); }
                        vacant = Some(index);
                    }
                }
            }
        }
        let empty = read_group(c, pos, Ghost(|x: u8| x == EMPTY), EMPTY, false);
        if empty != 0 {
            return match vacant { Some(v) => Some(InsertSlot::Vacant(v)), None => None };
        }
        let next = probe_next(pos, stride, mask);
        pos = next.0;
        stride = next.1;
        if stride > mask {
            return match vacant { Some(v) => Some(InsertSlot::Vacant(v)), None => None };
        }
    }
}

/// `RawTable::vacant`: a returned slot is vacant and below the buckets.
fn vacant(c: &Vec<u8>, b: usize, hash: u64) -> (r: Option<usize>)
    requires layout(c@, b as int),
    ensures r matches Some(i) ==> i < b && c@[i as int] >= 0x80,
{
    let mask = b - 1;
    let mut pos = (hash as usize) & mask;
    proof { mask_bound_bv(hash as usize, mask); }
    let mut stride = 0usize;
    let mut groups = groups(mask);
    while groups > 0
        invariant layout(c@, b as int), mask == b - 1, pos <= mask,
            stride <= 16 * (mask / 16 + 1 - groups), groups <= mask / 16 + 1,
        decreases groups,
    {
        let slots = read_vacant(c, pos);
        if slots != 0 {
            let lane_index = first(slots);
            let index = (pos + lane_index as usize) & mask;
            proof { wrap_lane(c@, b, pos, lane_index as int); }
            let byte = c[index];
            if byte & 0x80 != 0 {
                proof { assert(byte & 0x80 != 0 ==> byte >= 0x80) by(bit_vector); }
                return Some(index);
            }
            proof {
                assert(lane(slots, lane_index as int));
                assert(c@[pos + lane_index] >= 0x80);
                assert(byte & 0x80 == 0 ==> byte < 0x80) by(bit_vector);
                if b >= 16 { assert(c@[pos + lane_index] == c@[index as int]); }
                assert(b < 16);
            }
            let first_group = read_vacant(c, 0);
            let index = if first_group != 0 { first(first_group) as usize } else { 16 };
            proof {
                if first_group != 0 { assert(lane(first_group, index as int)); }
                if index < b { assert(first_group != 0); assert(c@[0 + index] >= 0x80); }
            }
            return if index < b { Some(index) } else { None };
        }
        groups = groups - 1;
        if groups != 0 {
            let next = probe_next(pos, stride, mask);
            pos = next.0;
            stride = next.1;
        }
    }
    None
}

// ---- Scan composed with a write to the visited slot: `try_retain`,
// `ExtractIf::try_next`, the retire step of `IntoIter` and `Drain`.

/// Writing an EMPTY or DELETED byte at a visited slot `i` (below the frontier
/// bound `i + 1`) keeps the frontier: the cached lanes are after `i`, later
/// groups start after `i`, and the mirror lies past the scanned bytes.
proof fn write_keeps_frontier(c: Seq<u8>, buckets: int, s: ScanState, i: int, v: u8)
    requires layout(c, buckets), frontier(c, buckets, s, i + 1), 0 <= i < buckets, full(c[i]),
        v == EMPTY || v == DELETED,
    ensures frontier(set_slot(c, buckets, i, v), buckets, s, i + 1),
{
    let d = set_slot(c, buckets, i, v);
    set_slot_counts(c, buckets, i, v, is_full());
    let m = mirror(i, buckets);
    assert(m == i || m >= upper(buckets));
    // The counts from the frontier on do not see `i` (below) or the mirror (past `upper`).
    count_update(c, upper(buckets), i, v, is_full());
    count_same(c.update(i, v), d, upper(buckets), is_full());
    assert(s.group as int > i);
    count_update(c, s.group as int, i, v, is_full());
    count_same(c.update(i, v), d, s.group as int, is_full());
    assert forall|j: int| 0 <= j < 16 && #[trigger] lane(s.bits, j) implies
        full(d[s.group - 16 + j]) && i + 1 <= s.group - 16 + j < buckets by {
        assert(d[s.group - 16 + j] == c[s.group - 16 + j]);
    }
}

/// `HashMap::try_retain`: each visited slot whose predicate answer is false
/// is erased (`RawTable::erase`, EMPTY or DELETED by the neighbourhood); the
/// table stays valid with its counts, and every pair is visited once.
fn try_retain(c: &mut Vec<u8>, buckets: usize, len: &mut usize, growth: &mut usize, keep: &Vec<bool>, tomb: &Vec<bool>)
    -> (visits: Ghost<Seq<int>>)
    requires table(old(c)@, buckets as int, *old(len) as int, *old(growth) as int),
    ensures table(final(c)@, buckets as int, *final(len) as int, *final(growth) as int), increasing(visits@),
        visits@.len() == *old(len),
{
    let ghost mut seen: Seq<int> = Seq::empty();
    let ghost mut lo: int = 0;
    proof { scan_new(c@, buckets as int, *len as int); count_bound(c@, buckets as int, is_full()); }
    let mut s = ScanState { group: 0, bits: 0, remaining: *len };
    let mut k = 0usize;
    loop
        invariant table(c@, buckets as int, *len as int, *growth as int), frontier(c@, buckets as int, s, lo),
            seen.len() + s.remaining == *old(len), increasing(seen), lo >= 0,
            forall|q: int| 0 <= q < seen.len() ==> 0 <= #[trigger] seen[q] < lo,
        ensures s.remaining == 0, seen.len() == *old(len), increasing(seen),
        decreases s.remaining,
    {
        let r = scan_next(c, buckets, &mut s, Ghost(lo));
        match r {
            None => { break; }
            Some(i) => {
                proof { seen = seen.push(i as int); lo = i + 1; }
                if !pick(keep, k) {
                    let v = if pick(tomb, k) { DELETED } else { EMPTY };
                    proof {
                        write_keeps_frontier(c@, buckets as int, s, i as int, v);
                        erase_keeps_table(c@, buckets as int, *len as int, *growth as int, i as int, v);
                        count_bound(c@, buckets as int, is_full());
                        count_bound(c@, buckets as int, is_deleted());
                        count_mono(c@, 0, buckets as int, is_full());
                    }
                    set_control(c, buckets, i, v);
                    *len = *len - 1;
                    if v == EMPTY {
                        *growth = *growth + 1;
                    }
                }
                k = if k < usize::MAX { k + 1 } else { k };
            }
        }
    }
    Ghost(seen)
}

/// The retire step of `IntoIter::next` and `Drain::next` (when the pair
/// needs drop): the visited slot becomes EMPTY and `len` drops by one, with
/// the scan frontier kept.
fn retire_next(c: &mut Vec<u8>, buckets: usize, len: &mut usize, s: &mut ScanState, Ghost(lo): Ghost<int>) -> (r: Option<usize>)
    requires layout(old(c)@, buckets as int), *old(len) as int == count(old(c)@, buckets as int, is_full()),
        frontier(old(c)@, buckets as int, *old(s), lo),
    ensures layout(final(c)@, buckets as int), *final(len) as int == count(final(c)@, buckets as int, is_full()),
        match r {
            Some(i) => lo <= i < buckets && full(old(c)@[i as int]) && final(c)@[i as int] == EMPTY
                && frontier(final(c)@, buckets as int, *final(s), i + 1) && *final(len) == *old(len) - 1
                && final(s).remaining == old(s).remaining - 1,
            None => old(s).remaining == 0 && final(c)@ == old(c)@ && *final(len) == *old(len),
        },
{
    let r = scan_next(c, buckets, s, Ghost(lo));
    if let Some(i) = r {
        proof {
            write_keeps_frontier(c@, buckets as int, *s, i as int, EMPTY);
            retire_keeps_len(c@, buckets as int, *len as int, i as int);
            count_bound(c@, buckets as int, is_full());
        }
        set_control(c, buckets, i, EMPTY);
        *len = *len - 1;
    }
    r
}

/// `ExtractIf::try_next`: scan until the predicate answers true, then erase
/// that slot; the table stays valid and the frontier is kept.
fn extract_if_next(c: &mut Vec<u8>, buckets: usize, len: &mut usize, growth: &mut usize, s: &mut ScanState,
    Ghost(lo): Ghost<int>, hit: &Vec<bool>, tomb: &Vec<bool>) -> (r: Option<usize>)
    requires table(old(c)@, buckets as int, *old(len) as int, *old(growth) as int),
        frontier(old(c)@, buckets as int, *old(s), lo), lo >= 0,
    ensures table(final(c)@, buckets as int, *final(len) as int, *final(growth) as int),
        match r {
            Some(i) => lo <= i < buckets && full(old(c)@[i as int]) && *final(len) == *old(len) - 1
                && frontier(final(c)@, buckets as int, *final(s), i + 1),
            None => final(s).remaining == 0,
        },
{
    let ghost mut cur = lo;
    let mut k = 0usize;
    loop
        invariant table(c@, buckets as int, *len as int, *growth as int), frontier(c@, buckets as int, *s, cur),
            cur >= lo, c@ == old(c)@, *len == *old(len), *growth == *old(growth),
        ensures s.remaining == 0, c@ == old(c)@, *len == *old(len), *growth == *old(growth),
        decreases s.remaining,
    {
        let r = scan_next(c, buckets, s, Ghost(cur));
        match r {
            None => { break; }
            Some(i) => {
                if pick(hit, k) {
                    let v = if pick(tomb, k) { DELETED } else { EMPTY };
                    proof {
                        write_keeps_frontier(c@, buckets as int, *s, i as int, v);
                        erase_keeps_table(c@, buckets as int, *len as int, *growth as int, i as int, v);
                        count_bound(c@, buckets as int, is_full());
                        count_bound(c@, buckets as int, is_deleted());
                    }
                    set_control(c, buckets, i, v);
                    *len = *len - 1;
                    if v == EMPTY { *growth = *growth + 1; }
                    return Some(i);
                }
                proof { cur = i + 1; }
                k = if k < usize::MAX { k + 1 } else { k };
            }
        }
    }
    None
}

// ---- Copies: `try_clone` (per-slot copy, then the whole control array, as
// `try_clone_copy`), `resize`, and the insert step of `try_clone_in`.

/// `HashMap::try_clone`: the result counts the full source slots one by one,
/// then takes every control byte and the source `growth`; it is a valid table
/// with the source counts.
fn try_clone(src: &Vec<u8>, buckets: usize, len: usize, growth: usize) -> (out: (Vec<u8>, usize, usize))
    requires table(src@, buckets as int, len as int, growth as int),
    ensures table(out.0@, buckets as int, out.1 as int, out.2 as int), out.0@ == src@, out.1 == len, out.2 == growth,
{
    let n = buckets + 16;
    let mut dst: Vec<u8> = Vec::new();
    let mut k = 0usize;
    while k < n
        invariant n == buckets + 16, k <= n, dst@.len() == k, forall|j: int| 0 <= j < k ==> #[trigger] dst@[j] == EMPTY,
        decreases n - k,
    {
        dst.push(EMPTY);
        k = k + 1;
    }
    proof {
        empty_table_exists(buckets as int);
        assert(dst@ =~= Seq::new((buckets + 16) as nat, |j: int| EMPTY));
    }
    let mut dlen = 0usize;
    let mut index = 0usize;
    while index < buckets
        invariant layout(dst@, buckets as int), table(src@, buckets as int, len as int, growth as int),
            index <= buckets, dlen as int == count(dst@, buckets as int, is_full()),
            dlen as int == count(src@, index as int, is_full()),
            forall|j: int| 0 <= j < index ==> #[trigger] dst@[j] == (if full(src@[j]) { src@[j] } else { EMPTY }),
            forall|j: int| index <= j < buckets ==> #[trigger] dst@[j] == EMPTY,
        decreases buckets - index,
    {
        let b = src[index];
        if b & 0x80 == 0 {
            proof {
                assert(b & 0x80 == 0 ==> b < 0x80) by(bit_vector);
                set_slot_counts(dst@, buckets as int, index as int, b, is_full());
                count_bound(src@, buckets as int, is_full());
                count_mono(src@, index as int + 1, buckets as int, is_full());
            }
            set_control(&mut dst, buckets, index, b);
            dlen = dlen + 1;
        } else {
            proof { assert(b & 0x80 != 0 ==> b >= 0x80) by(bit_vector); }
        }
        index = index + 1;
    }
    // `ptr::copy_nonoverlapping` of all `buckets + 16` control bytes.
    let mut k = 0usize;
    while k < n
        invariant n == buckets + 16, n == dst@.len(), n == src@.len(), k <= n,
            forall|j: int| 0 <= j < k ==> #[trigger] dst@[j] == src@[j],
        decreases n - k,
    {
        dst.set(k, src[k]);
        k = k + 1;
    }
    proof { assert(dst@ =~= src@); }
    (dst, dlen, growth)
}

/// `HashMap::resize`: every scanned source pair is placed by `vacant` in a
/// fresh table of `nb` buckets; the result is a valid table holding `len`
/// pairs with `growth = capacity_for(nb - 1) - len`, or an error (the source
/// is never written).
fn resize(src: &Vec<u8>, buckets: usize, len: usize, nb: usize, hashes: &Vec<u64>) -> (out: Option<(Vec<u8>, usize, usize)>)
    requires layout(src@, buckets as int), len as int == count(src@, buckets as int, is_full()), shape(nb as int),
    ensures out matches Some(t) ==> table(t.0@, nb as int, t.1 as int, t.2 as int) && t.1 == len
        && t.2 as int == capacity_for(nb - 1) - len,
{
    let n = nb + 16;
    let mut dst: Vec<u8> = Vec::new();
    let mut k = 0usize;
    while k < n
        invariant n == nb + 16, k <= n, dst@.len() == k, forall|j: int| 0 <= j < k ==> #[trigger] dst@[j] == EMPTY,
        decreases n - k,
    {
        dst.push(EMPTY);
        k = k + 1;
    }
    proof {
        empty_table_exists(nb as int);
        assert(dst@ =~= Seq::new((nb + 16) as nat, |j: int| EMPTY));
        count_all_empty(dst@, nb as int);
        scan_new(src@, buckets as int, len as int);
        count_bound(src@, buckets as int, is_full());
    }
    let mut s = ScanState { group: 0, bits: 0, remaining: len };
    let ghost mut lo: int = 0;
    let mut placed = 0usize;
    let mut q = 0usize;
    loop
        invariant layout(dst@, nb as int), layout(src@, buckets as int), frontier(src@, buckets as int, s, lo),
            placed as int == count(dst@, nb as int, is_full()), count(dst@, nb as int, is_deleted()) == 0,
            placed + s.remaining == len, lo >= 0,
        ensures s.remaining == 0, placed == len, layout(dst@, nb as int),
            placed as int == count(dst@, nb as int, is_full()), count(dst@, nb as int, is_deleted()) == 0,
        decreases s.remaining,
    {
        let r = scan_next(src, buckets, &mut s, Ghost(lo));
        match r {
            None => { break; }
            Some(i) => {
                proof { lo = i + 1; }
                let h = if q < hashes.len() { hashes[q] } else { 0 };
                q = if q < usize::MAX { q + 1 } else { q };
                let target = vacant(&dst, nb, h);
                match target {
                    None => { return None; }
                    Some(t) => {
                        let tg = tag(h);
                        proof {
                            // No DELETED in the destination: a vacant byte is EMPTY.
                            if dst@[t as int] == DELETED { count_none_contra(dst@, nb as int, t as int); }
                            set_slot_counts(dst@, nb as int, t as int, tg, is_full());
                            set_slot_counts(dst@, nb as int, t as int, tg, is_deleted());
                            count_bound(dst@, nb as int, is_full());
                        }
                        set_control(&mut dst, nb, t, tg);
                        placed = placed + 1;
                    }
                }
            }
        }
    }
    let cap = if nb - 1 < 8 { nb - 1 } else { nb / 8 * 7 };
    if cap < len {
        return None;
    }
    Some((dst, len, cap - len))
}

/// A DELETED byte below `n` makes the DELETED count positive.
proof fn count_none_contra(c: Seq<u8>, n: int, t: int)
    requires 0 <= t < n <= c.len(), c[t] == DELETED,
    ensures count(c, n, is_deleted()) > 0,
    decreases n,
{
    if n - 1 > t { count_none_contra(c, n - 1, t); }
}

/// The raw part of `HashMap::try_insert` (used by `try_clone_in`): an
/// occupied answer replaces nothing in the control bytes; a vacant answer is
/// filled with the tag when growth allows it (an EMPTY byte needs growth).
fn insert_one(c: &mut Vec<u8>, buckets: usize, len: &mut usize, growth: &mut usize, hash: u64, o: &Vec<bool>) -> (placed: bool)
    requires table(old(c)@, buckets as int, *old(len) as int, *old(growth) as int),
    ensures table(final(c)@, buckets as int, *final(len) as int, *final(growth) as int),
        placed ==> *final(len) == *old(len) + 1,
        !placed ==> *final(len) == *old(len),
{
    let r = find_insert(c, buckets, hash, o);
    match r {
        Some(InsertSlot::Vacant(i)) => {
            let byte = c[i];
            proof { assert(class(c@[i as int])); }
            if byte == EMPTY && *growth == 0 {
                return false;
            }
            let t = tag(hash);
            proof {
                insert_keeps_table(c@, buckets as int, *len as int, *growth as int, i as int, t);
                count_bound(c@, buckets as int, is_full());
            }
            set_control(c, buckets, i, t);
            *len = *len + 1;
            if byte == EMPTY { *growth = *growth - 1; }
            true
        }
        _ => false,
    }
}

// ---- `RawTable::rehash`.

/// `RawTable::rehash`. Phase one marks every full slot pending (DELETED) and
/// every other slot EMPTY. Phase two places each pending pair: in its group
/// (the byte becomes the tag), into an EMPTY slot (moved, the old slot
/// becomes EMPTY), or swapped with another pending pair (the pending count
/// drops). Throughout, `len` counts the full and the pending slots. The end
/// is a valid table without tombstones and `growth = capacity_for - len`. A
/// failed `vacant` or a `hash` that unwinds leaves the loop invariant, which
/// is the precondition of the `pending` run of `Clear::run`.
fn rehash(c: &mut Vec<u8>, buckets: usize, len: &mut usize, growth: &mut usize, hashes: &Vec<u64>, unwinds: &Vec<bool>)
    -> (ok: bool)
    requires table(old(c)@, buckets as int, *old(len) as int, *old(growth) as int), *old(growth) >= 0,
    ensures table(final(c)@, buckets as int, *final(len) as int, *final(growth) as int),
        ok ==> *final(len) == *old(len) && count(final(c)@, buckets as int, is_deleted()) == 0,
{
    let ghost c0 = c@;
    proof {
        count_bound(c@, buckets as int, is_full());
        count_bound(c@, buckets as int, is_deleted());
    }
    let mut i = 0usize;
    while i < buckets
        invariant layout(c@, buckets as int), i <= buckets, *len == *old(len),
            // Pending pairs are the DELETED bytes of the processed prefix; the
            // tombstones after it are not pairs.
            *len as int == count(c@, buckets as int, is_full()) + count(c@, i as int, is_deleted()),
            forall|j: int| 0 <= j < i ==> (#[trigger] c@[j] == DELETED || c@[j] == EMPTY),
            forall|j: int| i <= j < buckets ==> #[trigger] c@[j] == c0[j],
            *len as int <= capacity_for(buckets - 1),
        decreases buckets - i,
    {
        let b = c[i];
        let v = if b & 0x80 == 0 { DELETED } else { EMPTY };
        let ghost before = c@;
        proof {
            assert(b & 0x80 == 0 ==> b < 0x80) by(bit_vector);
            assert(b & 0x80 != 0 ==> b >= 0x80) by(bit_vector);
            set_slot_counts(c@, buckets as int, i as int, v, is_full());
        }
        set_control(c, buckets, i, v);
        proof {
            set_slot_counts(before, buckets as int, i as int, v, is_deleted());
            count_same(before, c@, i as int, is_deleted());
        }
        i = i + 1;
    }
    let mut index = 0usize;
    let mut q = 0usize;
    while index < buckets
        invariant layout(c@, buckets as int), index <= buckets, *len == *old(len),
            *len as int == count(c@, buckets as int, is_full()) + count(c@, buckets as int, is_deleted()),
            not_before(c@, index as int, is_deleted()), *len as int <= capacity_for(buckets - 1),
        decreases buckets - index,
    {
        if c[index] != DELETED {
            index = index + 1;
            continue;
        }
        loop
            invariant_except_break c@[index as int] == DELETED,
            invariant layout(c@, buckets as int), index < buckets, *len == *old(len),
                *len as int == count(c@, buckets as int, is_full()) + count(c@, buckets as int, is_deleted()),
                not_before(c@, index as int, is_deleted()), *len as int <= capacity_for(buckets - 1),
            ensures layout(c@, buckets as int), *len == *old(len), c@[index as int] != DELETED,
                *len as int == count(c@, buckets as int, is_full()) + count(c@, buckets as int, is_deleted()),
                not_before(c@, index as int, is_deleted()), *len as int <= capacity_for(buckets - 1),
            decreases count(c@, buckets as int, is_deleted()),
        {
            if pick(unwinds, q) {
                // `hash` unwinds: the guard runs `Clear::run` with `pending`.
                let mut at = 0usize;
                proof { count_bound(c@, buckets as int, is_full()); }
                let _ = clear_run(c, buckets, len, growth, &mut at, true);
                return false;
            }
            let value = if q < hashes.len() { hashes[q] } else { 0 };
            q = if q < usize::MAX { q + 1 } else { q };
            let target = vacant(c, buckets, value);
            let target = match target {
                Some(t) => t,
                None => {
                    let mut at = 0usize;
                    proof { count_bound(c@, buckets as int, is_full()); }
                    let _ = clear_run(c, buckets, len, growth, &mut at, true);
                    return false;
                }
            };
            let mask = buckets - 1;
            let start = (value as usize) & mask;
            let a = index.wrapping_add(buckets).wrapping_sub(start) & mask;
            let bb = target.wrapping_add(buckets).wrapping_sub(start) & mask;
            let t = tag(value);
            if a / 16 == bb / 16 {
                proof {
                    set_slot_counts(c@, buckets as int, index as int, t, is_full());
                    set_slot_counts(c@, buckets as int, index as int, t, is_deleted());
                }
                set_control(c, buckets, index, t);
                break;
            }
            let previous = c[target];
            proof {
                assert(class(previous));
                assert(previous == EMPTY || previous == DELETED);
                assert(target != index) by {
                    // `a` and `bb` are equal when the slots are.
                }
            }
            proof {
                set_slot_counts(c@, buckets as int, target as int, t, is_full());
                set_slot_counts(c@, buckets as int, target as int, t, is_deleted());
                if previous == DELETED { count_none_contra(c@, buckets as int, target as int); }
            }
            let ghost before = c@;
            set_control(c, buckets, target, t);
            proof { assert(c@[index as int] == before[index as int]); }
            if previous == EMPTY {
                proof {
                    set_slot_counts(c@, buckets as int, index as int, EMPTY, is_full());
                    set_slot_counts(c@, buckets as int, index as int, EMPTY, is_deleted());
                }
                set_control(c, buckets, index, EMPTY);
                break;
            }
            // Swap: `index` keeps a pending pair; the pending count dropped.
            proof {
                assert forall|j: int| 0 <= j < index implies !is_deleted()(#[trigger] c@[j]) by {
                    if j == target as int { assert(c@[j] == t); } else { assert(c@[j] == before[j] || j == mirror(target as int, buckets as int)); }
                }
            }
        }
        index = index + 1;
    }
    proof {
        count_none(c@, buckets as int, is_deleted());
        count_bound(c@, buckets as int, is_full());
    }
    *growth = (if buckets - 1 < 8 { buckets - 1 } else { buckets / 8 * 7 }) - *len;
    true
}

/// `RawTable::try_clone_copy`: all `buckets + 16` control bytes are copied
/// and the counts taken from the source; the copy is a valid table.
fn try_clone_copy(src: &Vec<u8>, buckets: usize, len: usize, growth: usize) -> (out: (Vec<u8>, usize, usize))
    requires table(src@, buckets as int, len as int, growth as int),
    ensures table(out.0@, buckets as int, out.1 as int, out.2 as int), out.0@ == src@,
{
    let n = buckets + 16;
    let mut dst: Vec<u8> = Vec::new();
    let mut k = 0usize;
    while k < n
        invariant n == buckets + 16, n == src@.len(), k <= n, dst@.len() == k,
            forall|j: int| 0 <= j < k ==> #[trigger] dst@[j] == src@[j],
        decreases n - k,
    {
        dst.push(src[k]);
        k = k + 1;
    }
    proof { assert(dst@ =~= src@); }
    (dst, len, growth)
}

/// `HashMap::try_clone_in`: a read-only scan of the source (`Iter`) visits
/// `len` pairs; each is inserted into the result by the raw insert step.
fn try_clone_in(src: &Vec<u8>, buckets: usize, len: usize, dst: &mut Vec<u8>, nb: usize, dlen: &mut usize,
    dgrowth: &mut usize, hashes: &Vec<u64>, o: &Vec<bool>) -> (visited: usize)
    requires layout(src@, buckets as int), len as int == count(src@, buckets as int, is_full()),
        table(old(dst)@, nb as int, *old(dlen) as int, *old(dgrowth) as int),
    ensures visited == len, table(final(dst)@, nb as int, *final(dlen) as int, *final(dgrowth) as int),
{
    proof { scan_new(src@, buckets as int, len as int); count_bound(src@, buckets as int, is_full()); }
    let mut s = ScanState { group: 0, bits: 0, remaining: len };
    let ghost mut lo: int = 0;
    let mut visited = 0usize;
    let mut q = 0usize;
    loop
        invariant layout(src@, buckets as int), frontier(src@, buckets as int, s, lo), lo >= 0,
            visited + s.remaining == len, table(dst@, nb as int, *dlen as int, *dgrowth as int),
        ensures visited == len, table(dst@, nb as int, *dlen as int, *dgrowth as int),
        decreases s.remaining,
    {
        match scan_next(src, buckets, &mut s, Ghost(lo)) {
            None => { break; }
            Some(i) => {
                proof { lo = i + 1; }
                visited = visited + 1;
                let h = if q < hashes.len() { hashes[q] } else { 0 };
                q = if q < usize::MAX { q + 1 } else { q };
                let _ = insert_one(dst, nb, dlen, dgrowth, h, o);
            }
        }
    }
    visited
}

/// `IntoIter::fold` and `Drain::fold` (when the pair needs drop): the scan of
/// `fold_indices` with the retire step on every visit; the callback sees
/// `len` slots in increasing order and every byte it saw is EMPTY after.
fn retire_fold(c: &mut Vec<u8>, buckets: usize, len: &mut usize) -> (visits: Ghost<Seq<int>>)
    requires layout(old(c)@, buckets as int), *old(len) as int == count(old(c)@, buckets as int, is_full()),
    ensures layout(final(c)@, buckets as int), *final(len) == 0, visits@.len() == *old(len), increasing(visits@),
        forall|k: int| 0 <= k < visits@.len() ==> 0 <= #[trigger] visits@[k] < buckets && full(old(c)@[visits@[k]])
            && final(c)@[visits@[k]] == EMPTY,
{
    proof { scan_new(c@, buckets as int, *len as int); count_bound(c@, buckets as int, is_full()); }
    let mut s = ScanState { group: 0, bits: 0, remaining: *len };
    let ghost mut seen: Seq<int> = Seq::empty();
    let ghost mut lo: int = 0;
    let ghost c0 = c@;
    while s.remaining > 0
        invariant layout(c@, buckets as int), frontier(c@, buckets as int, s, lo), lo >= 0,
            *len as int == count(c@, buckets as int, is_full()), seen.len() + s.remaining == *old(len),
            increasing(seen), s.remaining == *len,
            forall|k: int| 0 <= k < seen.len() ==> 0 <= #[trigger] seen[k] < lo && seen[k] < buckets
                && full(c0[seen[k]]) && c@[seen[k]] == EMPTY,
            forall|j: int| lo <= j < buckets ==> #[trigger] c@[j] == c0[j],
        ensures s.remaining == 0,
        decreases s.remaining,
    {
        if !fill_group(c, buckets, &mut s, Ghost(lo)) {
            break;
        }
        let ghost start = s.remaining;
        while s.bits != 0
            invariant layout(c@, buckets as int), frontier(c@, buckets as int, s, lo), lo >= 0,
                *len as int == count(c@, buckets as int, is_full()), seen.len() + s.remaining == *old(len),
                increasing(seen), s.remaining == *len, s.remaining < start || s.bits != 0, s.remaining <= start,
                forall|k: int| 0 <= k < seen.len() ==> 0 <= #[trigger] seen[k] < lo && seen[k] < buckets
                    && full(c0[seen[k]]) && c@[seen[k]] == EMPTY,
                forall|j: int| lo <= j < buckets ==> #[trigger] c@[j] == c0[j],
            decreases pc(s.bits, 16),
        {
            let i = take_cached(c, buckets, &mut s, Ghost(lo));
            proof {
                pc_bound(s.bits, 16);
                write_keeps_frontier(c@, buckets as int, s, i as int, EMPTY);
                retire_keeps_len(c@, buckets as int, *len as int, i as int);
                set_slot_counts(c@, buckets as int, i as int, EMPTY, is_full());
                count_bound(c@, buckets as int, is_full());
            }
            set_control(c, buckets, i, EMPTY);
            *len = *len - 1;
            proof { seen = seen.push(i as int); lo = i + 1; }
        }
    }
    Ghost(seen)
}


// ---- Step 6 (coordinator request after `652578e`): the callers of the
// accessors `slot`, `control`, `erase`, `insert_at`, `replace_key`,
// `allocation` and of `RawTable::allocate`. Each function below is the image
// of pinned product bodies (`scripts/hash_local.py`, `PROJECTION`); its
// `ensures` is the `requires` of the contract its rows are bound to.

/// A full slot below the buckets is counted: `len >= 1`.
proof fn full_counted(c: Seq<u8>, n: int, t: int)
    requires 0 <= t < n <= c.len(), full(c[t]),
    ensures count(c, n, is_full()) >= 1,
    decreases n,
{
    if n - 1 > t { full_counted(c, n - 1, t); }
}

/// `capacity_for(buckets - 1) <= buckets - 1` for a live shape.
proof fn capacity_below_mask(b: int)
    requires shape(b),
    ensures 0 <= capacity_for(b - 1) <= b - 1,
{
    if b - 1 >= 8 {
        assert((b - 1 + 1) / 8 * 7 <= b - 1) by(nonlinear_arith) requires b >= 9;
    }
}

/// `HashMap::find` (`is_empty` first, then `RawTable::find`) and the lookups
/// that use its index: `get`, `get_key_value`, `get_mut`, `remove_entry`,
/// `HashMap::entry` (the index of an `OccupiedEntry`). A found index is a full
/// slot below the buckets (`hash_slot_caller`); the table then has `len >= 1`
/// and `len + growth <= mask` (`hash_erase_caller`).
fn lookup(c: &Vec<u8>, b: usize, len: usize, growth: usize, hash: u64, o: &Vec<bool>) -> (r: Option<usize>)
    requires table(c@, b as int, len as int, growth as int),
    ensures r matches Some(i) ==> i < b && full(c@[i as int]) && len >= 1 && len + growth <= b - 1,
{
    if len == 0 {
        return None;
    }
    let r = find(c, b, len, hash, o);
    proof {
        assert(((hash >> 57u64) as u8) < 0x80) by(bit_vector);
        if let Some(i) = r {
            full_counted(c@, b as int, i as int);
            capacity_below_mask(b as int);
        }
    }
    r
}

/// `HashMap::try_insert` and `try_replace_key`, the occupied answer of
/// `find_insert`: a full slot below the buckets (`slot`, `replace_key`).
fn occupied(c: &Vec<u8>, b: usize, hash: u64, o: &Vec<bool>) -> (r: Option<InsertSlot>)
    requires layout(c@, b as int),
    ensures match r {
        Some(InsertSlot::Occupied(i)) => i < b && full(c@[i as int]),
        Some(InsertSlot::Vacant(i)) => i < b && vacant_byte(c@[i as int]),
        None => true,
    },
{
    let r = find_insert(c, b, hash, o);
    proof { assert(((hash >> 57u64) as u8) < 0x80) by(bit_vector); }
    r
}

/// `Iter::next`/`IterMut::next`: the index of `Scan::next` is a full slot
/// below the buckets; the pointer `ctrl - (index + 1)` is the slot of `slot`.
fn iter_next(c: &Vec<u8>, buckets: usize, s: &mut ScanState, Ghost(lo): Ghost<int>) -> (r: Option<usize>)
    requires layout(c@, buckets as int), frontier(c@, buckets as int, *old(s), lo),
    ensures r matches Some(i) ==> i < buckets && full(c@[i as int]) && frontier(c@, buckets as int, *final(s), i + 1),
{
    scan_next(c, buckets, s, Ghost(lo))
}

/// `Iter::fold`/`IterMut::fold`: the indices of `Scan::fold_indices`, read
/// only (no control byte is written), each a full slot below the buckets,
/// strictly increasing (distinct, for the `IterMut` field borrows).
fn iter_fold(c: &Vec<u8>, buckets: usize, s: &mut ScanState) -> (visits: Ghost<Seq<int>>)
    requires layout(c@, buckets as int), frontier(c@, buckets as int, *old(s), 0),
    ensures increasing(visits@),
        forall|k: int| 0 <= k < visits@.len() ==> 0 <= #[trigger] visits@[k] < buckets && full(c@[visits@[k]]),
{
    fold_indices(c, buckets, s)
}

/// The duplicate-index loop of `try_get_disjoint_mut`: on success no found
/// physical index occurs twice (`hash_physical_duplicates`).
pub open spec fn distinct_found(v: Seq<Option<usize>>) -> bool {
    forall|a: int, b: int| 0 <= a < b < v.len() && (#[trigger] v[a]).is_some() ==> v[a] != #[trigger] v[b]
}
fn disjoint_check(indices: &Vec<Option<usize>>) -> (ok: bool)
    ensures ok ==> distinct_found(indices@),
{
    let mut k = 0usize;
    while k < indices.len()
        invariant k <= indices@.len(),
            forall|a: int, b: int| 0 <= a < k && a < b < indices@.len() && (#[trigger] indices@[a]).is_some()
                ==> indices@[a] != #[trigger] indices@[b],
        decreases indices@.len() - k,
    {
        let index = indices[k];
        if index.is_some() {
            let mut t = k + 1;
            while t < indices.len()
                invariant k < t <= indices@.len(), index == indices@[k as int], index.is_some(),
                    forall|b: int| k < b < t ==> indices@[k as int] != #[trigger] indices@[b],
                decreases indices@.len() - t,
            {
                if indices[t] == index {
                    return false;
                }
                t = t + 1;
            }
        }
        k = k + 1;
    }
    true
}

/// `raw::buckets_for`. `checked_mul`, `/` and `checked_next_power_of_two` are
/// core arithmetic; the last is the doubling loop here. A result is zero (for
/// zero) or a power of two of at least four (`hash_allocate_caller`) whose
/// capacity covers the request.
pub open spec fn pow2(b: usize) -> bool { b >= 1 && b & ((b - 1) as usize) == 0 }
proof fn double_pow2_bv(p: usize)
    requires p >= 1, p <= usize::MAX / 2, p & ((p - 1) as usize) == 0,
    ensures (p * 2) as usize & ((p * 2 - 1) as usize) == 0,
{
    let q = (p * 2) as usize;
    assert(q > p);
    assert(q == (p + p) as usize);
    assert(q & ((q - 1) as usize) == 0) by(bit_vector)
        requires p >= 1, q == (p + p) as usize, q > p, p & ((p - 1) as usize) == 0;
}
proof fn pow2_eighths(b: usize)
    requires pow2(b), b >= 16,
    ensures b % 8 == 0,
{
    assert(b % 8 == 0) by(bit_vector) requires b >= 16, b & ((b - 1) as usize) == 0;
}
fn buckets_for(capacity: usize) -> (r: Option<usize>)
    ensures r matches Some(b) ==> (b == 0 && capacity == 0) || (b >= 4 && pow2(b) && capacity_for(b - 1) >= capacity),
{
    if capacity == 0 {
        return Some(0);
    }
    if capacity < 4 {
        proof { assert(4usize & 3usize == 0) by(bit_vector); }
        return Some(4);
    }
    if capacity < 8 {
        proof { assert(8usize & 7usize == 0) by(bit_vector); }
        return Some(8);
    }
    if capacity > usize::MAX / 8 {
        return None;
    }
    let scaled = capacity * 8 / 7;
    let mut p = 1usize;
    proof { assert(1usize & 0usize == 0) by(bit_vector); }
    while p < scaled
        invariant p >= 1, p & ((p - 1) as usize) == 0, scaled == capacity * 8 / 7,
        decreases usize::MAX - p,
    {
        if p > usize::MAX / 2 {
            return None;
        }
        proof { double_pow2_bv(p); }
        p = p * 2;
    }
    proof {
        assert(scaled >= 9) by(nonlinear_arith) requires capacity >= 8, scaled == capacity * 8 / 7;
        if p < 16 {
            assert(p == 1 || p == 2 || p == 4 || p == 8) by(bit_vector) requires p >= 1, p < 16, p & ((p - 1) as usize) == 0;
        }
        pow2_eighths(p);
        let m = p / 8;
        // `7 * scaled > 8 * capacity - 8`, and `p >= scaled`; `p = 8m`.
        assert(7 * (scaled as int) > 8 * (capacity as int) - 8) by(nonlinear_arith)
            requires scaled == capacity * 8 / 7;
        assert(7 * (m as int) >= capacity) by(nonlinear_arith)
            requires p as int == 8 * (m as int), p >= scaled, 7 * (scaled as int) > 8 * (capacity as int) - 8;
        assert(capacity_for(p - 1) == (m as int) * 7) by(nonlinear_arith)
            requires p as int == 8 * (m as int), p >= 16;
    }
    Some(p)
}

/// `HashMap::try_reserve(1)` on a full-credit table, as `prepare_insert_at`
/// calls it (`growth == 0`). The empty table (`b == 0`, no bytes) is a state
/// of its own. A rehash keeps the buckets; a resize allocates
/// `buckets_for(max(len + 1, full + 1))` buckets. A bucket count above
/// `usize::MAX / 2` fails in `checked_sizes` (`hash_allocate_caller` ensures
/// `controls == buckets + 16 <= isize::MAX`), modelled as failure. On success
/// the table has growth credit (`growth >= 1`).
pub open spec fn live(c: Seq<u8>, b: int, len: int, growth: int) -> bool {
    (b == 0 && c.len() == 0 && len == 0 && growth == 0) || table(c, b, len, growth)
}
fn reserve_one(c: &mut Vec<u8>, b: &mut usize, len: &mut usize, growth: &mut usize, hashes: &Vec<u64>,
    unwinds: &Vec<bool>) -> (ok: bool)
    requires live(old(c)@, *old(b) as int, *old(len) as int, *old(growth) as int),
    ensures live(final(c)@, *final(b) as int, *final(len) as int, *final(growth) as int),
        ok ==> *final(b) >= 4 && *final(growth) >= 1,
{
    if *growth >= 1 {
        return true;
    }
    if *len == usize::MAX {
        return false;
    }
    let required = *len + 1;
    let full = if *b == 0 { 0 } else if *b - 1 < 8 { *b - 1 } else { *b / 8 * 7 };
    proof {
        if *b != 0 {
            capacity_below_mask(*b as int);
            count_bound(c@, *b as int, is_full());
            count_bound(c@, *b as int, is_deleted());
        }
    }
    if *b != 0 && required <= full / 2 {
        let ok = rehash(c, *b, len, growth, hashes, unwinds);
        if !ok {
            return false;
        }
        proof { count_bound(c@, *b as int, is_full()); }
        assert(*growth >= 1);
        return true;
    }
    if full == usize::MAX {
        return false;
    }
    let want = if required > full + 1 { required } else { full + 1 };
    let nb = match buckets_for(want) {
        Some(nb) => nb,
        None => { return false; }
    };
    if nb > usize::MAX / 2 {
        return false;
    }
    proof {
        assert(nb != 0);
        assert(shape(nb as int));
        // The early return of `resize` (same bucket count) is not taken.
        if *b != 0 { assert(capacity_for(*b - 1) == full as int); }
        assert(nb != *b);
    }
    // `resize` returns early when the bucket count is unchanged; the new
    // capacity exceeds `full`, so it is not.
    let source = if *b == 0 {
        proof { assert(4usize & 3usize == 0) by(bit_vector); empty_table_exists(4); }
        let mut e: Vec<u8> = Vec::new();
        let mut k = 0usize;
        while k < 20
            invariant k <= 20, e@.len() == k, forall|j: int| 0 <= j < k ==> #[trigger] e@[j] == EMPTY,
            decreases 20 - k,
        {
            e.push(EMPTY);
            k = k + 1;
        }
        proof {
            assert(e@ =~= Seq::new(20nat, |j: int| EMPTY));
            count_all_empty(e@, 4);
        }
        (e, 4usize)
    } else {
        (c.clone(), *b)
    };
    let (src, sb) = source;
    proof { assert(src@.len() == sb + 16); }
    match resize(&src, sb, *len, nb, hashes) {
        None => false,
        Some((t, l, g)) => {
            proof { assert(g as int == capacity_for(nb - 1) - l); assert(g >= 1); }
            *c = t;
            *b = nb;
            *len = l;
            *growth = g;
            true
        }
    }
}

/// `HashMap::prepare_insert_at` (and `prepare_insert`, no candidate): the
/// candidate of `find_insert` or the slot of `vacant` is used when there is
/// growth credit or the byte is a tombstone; otherwise `try_reserve(1)` and
/// `vacant` on the new table. The result meets `hash_insert_at_caller` (an
/// EMPTY byte has credit, a DELETED byte is counted) and is the index read
/// by `control` (`hash_set_control_caller`). Followed by `insert_at` it is
/// the index of the `OccupiedEntry` of `try_insert_entry` and of the value
/// borrow of `VacantEntry::initialize`: a full slot below the buckets.
fn prepare_insert_at(c: &mut Vec<u8>, b: &mut usize, len: &mut usize, growth: &mut usize, hash: u64,
    candidate: Option<usize>, hashes: &Vec<u64>, unwinds: &Vec<bool>) -> (r: Option<usize>)
    requires live(old(c)@, *old(b) as int, *old(len) as int, *old(growth) as int),
        candidate matches Some(i) ==> *old(b) >= 4 && i < *old(b) && vacant_byte(old(c)@[i as int]),
    ensures live(final(c)@, *final(b) as int, *final(len) as int, *final(growth) as int),
        r matches Some(i) ==> *final(b) >= 4 && i < *final(b)
            && (final(c)@[i as int] == EMPTY || final(c)@[i as int] == DELETED)
            && (final(c)@[i as int] == EMPTY ==> *final(growth) > 0)
            && (final(c)@[i as int] == DELETED ==> count(final(c)@, *final(b) as int, is_deleted()) > 0),
{
    let first = match candidate {
        Some(i) => Some(i),
        None => if *b == 0 { None } else { vacant(c, *b, hash) },
    };
    if let Some(index) = first {
        proof { assert(class(c@[index as int])); }
        if *growth > 0 || c[index] == DELETED {
            proof { if c@[index as int] == DELETED { count_none_contra(c@, *b as int, index as int); } }
            return Some(index);
        }
    }
    if !reserve_one(c, b, len, growth, hashes, unwinds) {
        return None;
    }
    let r = vacant(c, *b, hash);
    proof {
        if let Some(i) = r {
            assert(class(c@[i as int]));
            if c@[i as int] == DELETED { count_none_contra(c@, *b as int, i as int); }
        }
    }
    r
}

/// `insert_at` at the index of `prepare_insert_at`: the slot is full after.
fn insert_vacant_at(c: &mut Vec<u8>, b: &mut usize, len: &mut usize, growth: &mut usize, hash: u64,
    candidate: Option<usize>, hashes: &Vec<u64>, unwinds: &Vec<bool>) -> (r: Option<usize>)
    requires live(old(c)@, *old(b) as int, *old(len) as int, *old(growth) as int),
        candidate matches Some(i) ==> *old(b) >= 4 && i < *old(b) && vacant_byte(old(c)@[i as int]),
    ensures live(final(c)@, *final(b) as int, *final(len) as int, *final(growth) as int),
        r matches Some(i) ==> i < *final(b) && full(final(c)@[i as int]),
{
    let r = prepare_insert_at(c, b, len, growth, hash, candidate, hashes, unwinds);
    match r {
        None => None,
        Some(i) => {
            let byte = c[i];
            let t = tag(hash);
            proof {
                insert_keeps_table(c@, *b as int, *len as int, *growth as int, i as int, t);
                count_bound(c@, *b as int, is_full());
                capacity_below_mask(*b as int);
                count_bound(c@, *b as int, is_deleted());
            }
            set_control(c, *b, i, t);
            *len = *len + 1;
            if byte == EMPTY { *growth = *growth - 1; }
            Some(i)
        }
    }
}

/// `RawTable::allocation` and the drops of `Owner` and `Storage` (which call
/// it only when `mask != 0`): a live allocated table has a live shape
/// (`hash_allocation_caller`); the pairing of its pointer with the admitted
/// allocation is I3 (`paired_table_valid`, tools/memory-proof/hash-map.verus.rs).
proof fn allocated_shape(c: Seq<u8>, b: int, len: int, growth: int)
    requires live(c, b, len, growth), b != 0,
    ensures shape(b), b - 1 >= 3,
{}

} // verus!
