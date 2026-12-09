//! Actual product functions; Kani assertions in bounded arithmetic remain active.
use super::*;
#[kani::proof]
#[kani::unwind(17)]
fn group_masks_all_bytes() {
    let bytes: [u8; 16] = kani::any();
    let tag: u8 = kani::any();
    let equal = unsafe { group::matching(bytes.as_ptr(), tag) };
    let vacant = unsafe { group::vacant(bytes.as_ptr()) };
    assert_eq!(
        unsafe { group::any_empty(bytes.as_ptr()) },
        bytes.contains(&group::EMPTY)
    );
    assert_eq!(
        unsafe { group::first_vacant(bytes.as_ptr()) },
        group::first(vacant)
    );
    let vacancy = unsafe { group::Vacancy::load(bytes.as_ptr()) };
    assert_eq!(vacancy.found(), vacant != 0);
    assert_eq!(vacancy.lane(), group::first(vacant));
    for i in 0..16 {
        assert_eq!((equal >> i) & 1 != 0, bytes[i] == tag);
        assert_eq!((vacant >> i) & 1 != 0, bytes[i] & 128 != 0);
    }
    if equal != 0 {
        let first = group::first(equal);
        assert!(first < 16);
        assert_eq!(bytes[first], tag);
        let rest = group::clear_first(equal);
        assert!(rest < equal);
        assert_eq!(rest, equal & !(1u16 << first));
    }
}
#[kani::proof]
fn mirror_and_probe_all_machine_word_shapes() {
    let buckets: usize = kani::any();
    let i: usize = kani::any();
    kani::assume(buckets >= 4 && buckets <= isize::MAX as usize - 16);
    kani::assume(buckets.is_power_of_two());
    kani::assume(i < buckets);
    let m = raw::mirror(i, buckets);
    assert!(m < buckets + 16);
    assert!(m >= 16);
    assert_eq!(m & (buckets - 1), i);
    let stride: usize = kani::any();
    kani::assume(stride < buckets && stride % 16 == 0);
    let (next, step) = raw::probe_next(i, stride, buckets - 1);
    assert!(next < buckets);
    assert!(step <= buckets.max(16));
    assert_eq!(step % 16, 0);
    let group_read_end = i + 16;
    assert!(group_read_end < buckets + 16);
    assert!(i + 1 <= buckets);
    assert!(raw::tag(kani::any()) < 128);
}
#[kani::proof]
fn checked_layout_representative_sizes_all_capacities() {
    let size: usize = match kani::any::<u8>() % 3 {
        0 => 0,
        1 => 2,
        _ => 64,
    };
    let align: usize = 2;
    let buckets: usize = kani::any();
    kani::assume(align.is_power_of_two());
    // All possible native tuple layouts. Size is a multiple of its alignment.
    kani::assume(size <= isize::MAX as usize && size & (align - 1) == 0);
    if let Ok((layout, offset)) = raw::checked_layout(size, align, buckets) {
        assert!(layout.size() <= isize::MAX as usize);
        assert!(buckets <= isize::MAX as usize - 16);
        assert_eq!(offset & (align.max(16) - 1), 0);
        assert!(size.checked_mul(buckets).unwrap() <= offset);
        assert_eq!(
            offset.checked_add(buckets).unwrap().checked_add(16),
            Some(layout.size())
        );
        assert!(offset + buckets <= layout.size() - 16);
    }
}
#[kani::proof]
#[kani::unwind(20)]
fn actual_table_slot_publication_and_retirement() {
    let mut map = HashMap::<u8, u8>::with_hasher(RandomState::from_seed(0, 0));
    map.table = RawTable::allocate(4, crate::budget::Unmetered.budget()).unwrap();
    let a: u8 = kani::any();
    let v: u8 = kani::any();
    let h: u64 = kani::any();
    let i = match map.table.find_insert(h, |_| false) {
        Some(raw::InsertSlot::Vacant(i)) => i,
        _ => panic!("fresh table has a real vacancy"),
    };
    assert!(i < 4);
    unsafe {
        map.table.insert_at(i, h, (a, v));
    }
    assert_eq!(map.table.len.get(), 1);
    assert!(
        matches!(map.table.find_insert(h, |k| *k == a), Some(raw::InsertSlot::Occupied(j)) if j==i)
    );
    if let Some(raw::InsertSlot::Vacant(j)) = map.table.find_insert(h, |_| false) {
        assert!(j < 4);
        assert_ne!(j, i);
        assert!(unsafe { map.table.control(j) } & 0x80 != 0);
    } else {
        panic!("remaining growth has a real vacancy");
    }

    assert_eq!(unsafe { map.table.control(i) }, raw::tag(h));
    assert_eq!(unsafe { map.table.slot(i).read() }, (a, v));
    let copy = map.try_clone().unwrap();
    assert_eq!(unsafe { copy.table.control(i) }, raw::tag(h));
    assert_eq!(unsafe { copy.table.slot(i).read() }, (a, v));
    assert_eq!(copy.len(), 1);
    let mut iter = copy.iter();
    assert_eq!(iter.next(), Some((&a, &v)));
    assert_eq!(iter.next(), None);
    assert_eq!(unsafe { map.table.erase(i) }, (a, v));
    assert_eq!(map.table.len.get(), 0);
    assert_eq!(map.table.growth.get(), 3);
}

#[kani::proof]
#[kani::unwind(34)]
fn actual_insert_probe_keeps_tombstones_until_later_matches() {
    let mut map = HashMap::<u8, u8>::with_hasher(RandomState::from_seed(0, 0));
    map.table = RawTable::allocate(32, crate::budget::Unmetered.budget()).unwrap();
    for i in 0..17 {
        // SAFETY: distinct vacant slots, below the admitted 28-entry capacity.
        unsafe {
            map.table.insert_at(i, 0, (i as u8, 42));
        }
    }
    assert!(matches!(
        map.table.find_insert(0, |k| *k == 16),
        Some(raw::InsertSlot::Occupied(16))
    ));
    assert!(matches!(
        map.table.find_insert(0, |_| false),
        Some(raw::InsertSlot::Vacant(17))
    ));
    assert_eq!(unsafe { map.table.erase(0) }, (0, 42));
    assert_eq!(unsafe { map.table.control(0) }, group::DELETED);
    assert!(matches!(
        map.table.find_insert(0, |k| *k == 16),
        Some(raw::InsertSlot::Occupied(16))
    ));
    assert!(matches!(
        map.table.find_insert(0, |_| false),
        Some(raw::InsertSlot::Vacant(0))
    ));
    assert_eq!(map.len(), 16);
    map.clear();
    for i in 0..32 {
        // SAFETY: admitted controls, no FULL owner is being hidden.
        unsafe {
            map.table.set_control(i, group::DELETED);
        }
    }
    map.table.growth = Checked::new(0);
    assert!(matches!(
        map.table.find_insert(0, |_| false),
        Some(raw::InsertSlot::Vacant(0))
    ));
}

#[derive(Debug)]
struct SetKey {
    class: u8,
    identity: u8,
}
#[kani::proof]
#[kani::unwind(17)]
fn hash_set_replace_preserves_slot_class_length_and_credit() {
    let class: u8 = kani::any();
    let old: u8 = kani::any();
    let new: u8 = kani::any();
    let budget = crate::budget::Unmetered.budget();
    let mut owner = raw::Owner {
        table: RawTable::<SetKey, ()>::allocate(4, budget).unwrap(),
        budget,
    };
    let index = kani::any::<usize>() % 4;
    let hash = kani::any::<u64>();
    // The occupied-search proof supplies this FULL index. This kernel proves
    // the original replacement primitive, independently of hash-table probing.
    unsafe {
        owner.table.insert_at(
            index,
            hash,
            (
                SetKey {
                    class,
                    identity: old,
                },
                (),
            ),
        );
    }
    let capacity = owner.table.capacity();
    let tag = unsafe { owner.table.control(index) };
    let previous = unsafe {
        owner.table.replace_key(
            index,
            SetKey {
                class,
                identity: new,
            },
        )
    };
    assert_eq!(previous.class, class);
    assert_eq!(previous.identity, old);
    assert_eq!(owner.table.len.get(), 1);
    assert_eq!(owner.table.capacity(), capacity);
    assert_eq!(unsafe { owner.table.control(index) }, tag);
    let current = unsafe { &*owner.table.slot(index) };
    assert_eq!(current.0.class, class);
    assert_eq!(current.0.identity, new);
    assert_eq!(unsafe { owner.table.erase(index) }.0.identity, new);
    assert_eq!(owner.table.len.get(), 0);
}

// Issue #16 unit 5, owner trial dc06a68, part (1): the single-slot writers of
// the real product with `mask` a free word (every live shape `2^k - 1`,
// k >= 2, that `RawTable::allocate` admits). Each harness checks that the
// change of `len` and `growth` is the change of the class of the one written
// byte (full: high bit clear; empty: EMPTY), that the byte and its mirror are
// written, and that any other control byte is unchanged. The tombstone count
// is not a field: its change is that of the DELETED class of the same byte.
mod slot_trial {
    // CBMC encodes pointer offsets in 64 - 16 object bits: a table of 2^47 or
    // more buckets of (u8, u8) is past 2^48 bytes and the offset checks fail
    // for the encoding, not the product (k = 47 fails, k <= 46 passes; with
    // `--object-bits 8`, k <= 53 passes). Sizes from 2^47 buckets are not covered.
    const TRIAL_K_LIMIT: u32 = 47;
    use super::*;

    fn full(b: u8) -> i128 {
        (b & 0x80 == 0) as i128
    }
    fn empty(b: u8) -> i128 {
        (b == group::EMPTY) as i128
    }
    fn byte<K, V>(t: &RawTable<K, V>, i: usize) -> u8 {
        unsafe { *t.ctrl.as_ptr().add(i) }
    }
    fn free_table<K, V>() -> RawTable<K, V> {
        let k: u32 = kani::any();
        kani::assume(k >= 2 && k < TRIAL_K_LIMIT);
        match RawTable::<K, V>::allocate(1usize << k, crate::budget::Unmetered.budget()) {
            Ok(t) => {
                kani::cover!(k >= 40, "a table of at least 2^40 buckets");
                kani::cover!(k < 4, "a table smaller than one group");
                t
            }
            Err(_) => {
                kani::assume(false);
                unreachable!()
            }
        }
    }

    // The same admitted layout and control offset as `RawTable::allocate`
    // (`raw::checked_layout`), but without the EMPTY fill: every control byte
    // starts arbitrary (fresh allocation contents are nondeterministic).
    fn free_storage<K, V>() -> RawTable<K, V> {
        let k: u32 = kani::any();
        kani::assume(k >= 2 && k < TRIAL_K_LIMIT);
        let buckets = 1usize << k;
        let (layout, offset) = match raw::checked_layout(
            core::mem::size_of::<(K, V)>(),
            core::mem::align_of::<(K, V)>(),
            buckets,
        ) {
            Ok(x) => x,
            Err(_) => {
                kani::assume(false);
                unreachable!()
            }
        };
        let base = unsafe { alloc::alloc::alloc(layout) };
        kani::assume(!base.is_null());
        let mut t = RawTable::<K, V>::empty();
        t.ctrl = unsafe { core::ptr::NonNull::new_unchecked(base.add(offset)) };
        t.mask = buckets - 1;
        kani::cover!(k >= 40, "storage of at least 2^40 buckets");
        kani::cover!(k < 4, "storage smaller than one group");
        t
    }

    #[kani::proof]
    fn trial_set_control_writes_the_byte_and_its_mirror_only() {
        let mut t = free_table::<u8, u8>();
        let buckets = t.mask + 1;
        let index: usize = kani::any();
        kani::assume(index < buckets);
        let value: u8 = kani::any();
        let j: usize = kani::any();
        kani::assume(j < buckets + group::WIDTH);
        let m = geometry::mirror(index, buckets);
        let (len, growth, before) = (t.len.get(), t.growth.get(), byte(&t, j));
        unsafe { t.set_control(index, value) };
        assert!(m < buckets + group::WIDTH);
        assert!(if index >= group::WIDTH {
            m == index
        } else {
            m >= group::WIDTH
        });
        assert_eq!(byte(&t, index), value);
        assert_eq!(byte(&t, m), value);
        if j != index && j != m {
            assert_eq!(byte(&t, j), before);
        }
        assert_eq!((t.len.get(), t.growth.get()), (len, growth));
        kani::cover!(index < group::WIDTH && m != index, "a mirrored byte");
        kani::cover!(index >= group::WIDTH, "an unmirrored byte");
    }

    #[kani::proof]
    fn trial_insert_at_counts_follow_the_slot_class() {
        let mut t = free_table::<u8, u8>();
        let buckets = t.mask + 1;
        let index: usize = kani::any();
        kani::assume(index < buckets);
        let old: u8 = kani::any();
        kani::assume(old == group::EMPTY || old == group::DELETED);
        unsafe { t.set_control(index, old) };
        let (len, growth): (usize, usize) = (kani::any(), kani::any());
        kani::assume(len < usize::MAX && (old != group::EMPTY || growth > 0));
        t.len = Checked::new(len);
        t.growth = Checked::new(growth);
        let j: usize = kani::any();
        kani::assume(j < buckets + group::WIDTH);
        let m = geometry::mirror(index, buckets);
        let before = byte(&t, j);
        let (hash, pair): (u64, (u8, u8)) = (kani::any(), kani::any());
        unsafe { t.insert_at(index, hash, pair) };
        let new = byte(&t, index);
        assert_eq!(new, raw::tag(hash));
        assert_eq!(byte(&t, m), new);
        assert_eq!(t.len.get() as i128 - len as i128, full(new) - full(old));
        assert_eq!(
            t.growth.get() as i128 - growth as i128,
            empty(new) - empty(old)
        );
        if j != index && j != m {
            assert_eq!(byte(&t, j), before);
        }
        assert_eq!(unsafe { t.slot(index).read() }, pair);
        kani::cover!(old == group::DELETED, "a tombstone reused");
        kani::cover!(old == group::EMPTY, "an empty slot used");
    }

    #[kani::proof]
    fn trial_erase_counts_follow_the_slot_class() {
        // Every control byte arbitrary; the slot and its mirror are then set
        // by the product writer.
        let mut t = free_storage::<u8, u8>();
        let buckets = t.mask + 1;
        let index: usize = kani::any();
        kani::assume(index < buckets);
        let m = geometry::mirror(index, buckets);
        let old: u8 = kani::any();
        kani::assume(old & 0x80 == 0);
        unsafe { t.set_control(index, old) };
        let pair: (u8, u8) = kani::any();
        unsafe { t.slot(index).write(pair) };
        let (len, growth): (usize, usize) = (kani::any(), kani::any());
        kani::assume(len > 0 && growth < usize::MAX);
        t.len = Checked::new(len);
        t.growth = Checked::new(growth);
        let j: usize = kani::any();
        kani::assume(j < buckets + group::WIDTH);
        let before = byte(&t, j);
        assert_eq!(unsafe { t.erase(index) }, pair);
        let new = byte(&t, index);
        assert!(new == group::EMPTY || new == group::DELETED);
        assert_eq!(byte(&t, m), new);
        assert_eq!(t.len.get() as i128 - len as i128, full(new) - full(old));
        assert_eq!(
            t.growth.get() as i128 - growth as i128,
            empty(new) - empty(old)
        );
        if j != index && j != m {
            assert_eq!(byte(&t, j), before);
        }
        kani::cover!(new == group::DELETED, "a tombstone left");
        kani::cover!(new == group::EMPTY, "an empty slot left");
    }
}
