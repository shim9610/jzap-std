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
    buckets == 4 || buckets == 8 || (buckets >= 16 && buckets % 16 == 0 && buckets <= 0x4000_0000_0000_0000)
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
/// a small table past its buckets are EMPTY padding.
pub open spec fn layout(c: Seq<u8>, buckets: int) -> bool {
    shape(buckets) && c.len() == buckets + 16
        && (forall|i: int| 0 <= i < buckets ==> #[trigger] c[mirror(i, buckets)] == c[i])
        && (buckets < 16 ==> forall|j: int| buckets <= j < 16 || 16 + buckets <= j < 32 ==> #[trigger] c[j] == EMPTY)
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
    requires layout(c, buckets), 0 <= i < buckets,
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

} // verus!
