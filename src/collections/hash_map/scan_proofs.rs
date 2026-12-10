//! An arbitrary valid control frontier, then one actual scanner transition.
use super::*;
fn remaining(group: usize, bits: u16, masks: [u16; 2]) -> usize {
    bits.count_ones() as usize
        + if group == 0 {
            masks[0].count_ones() as usize + masks[1].count_ones() as usize
        } else if group == 16 {
            masks[1].count_ones() as usize
        } else {
            0
        }
}
#[kani::proof]
#[kani::unwind(18)]
fn every_control_frontier_preserves_bounds_and_retirement() {
    let mut bytes: [u8; 48] = kani::any();
    for i in 0..16 {
        bytes[32 + i] = bytes[i];
    }
    let masks = unsafe {
        [
            !group::vacant(bytes.as_ptr()),
            !group::vacant(bytes.as_ptr().add(16)),
        ]
    };
    let group = (kani::any::<u8>() as usize % 3) * 16;
    let allowed = if group == 0 { 0 } else { masks[group / 16 - 1] };
    let bits = kani::any::<u16>() & allowed;
    let count = remaining(group, bits, masks);
    let mut scan = Scan {
        ctrl: NonNull::from(&mut bytes).cast(),
        mask: 31,
        group,
        bits,
        remaining: Checked::new(count),
    };
    // Exercise the fold fast step directly, without next's count guard.
    let result = if bits != 0 {
        Some(scan.take_cached())
    } else {
        scan.next()
    };
    match result {
        None => assert_eq!(count, 0),
        Some(index) => {
            assert!(index < 32);
            assert!(bytes[index] & 128 == 0);
            if group == 16 && index < 16 {
                assert!(bits & (1 << index) != 0);
            }
            if group == 32 {
                assert!(index >= 16);
                assert!(bits & (1 << (index - 16)) != 0);
            }
            assert_eq!(scan.remaining.get() + 1, count);
            assert!(scan.group <= 32 && scan.group % 16 == 0);
            let allowed = if scan.group == 0 {
                0
            } else {
                masks[scan.group / 16 - 1]
            };
            assert_eq!(scan.bits & !allowed, 0);
            assert_eq!(
                scan.remaining.get(),
                remaining(scan.group, scan.bits, masks)
            );
        }
    }
}

// Owner decision be2bd7f, step 1 (issue #16, unit 5): the per-slot retire step
// of `IntoIter` and `Drain` changes `table.len` and the slot byte together.
// This module is a descendant of `iter` (through `scan_proofs`, already
// declared there under `cfg(kani)`), so it reads the iterators' private
// `table` and `scan` fields; no product file changes. The pair needs drop, so
// the retire branch runs. `next` is checked with the bucket exponent free up
// to k <= 46 (the CBMC offset encoding limit of the trial); `fold` drops the
// iterator at its end, whose `Clear::run` loops over every group, so `fold`
// is checked with k <= 4 (one group) under an unwind bound.
mod retire {
    use super::*;
    const RETIRE_K_LIMIT: u32 = 47;

    pub(super) struct D(pub(super) u8);
    impl Drop for D {
        fn drop(&mut self) {
            self.0 = 0;
        }
    }

    fn byte<K, V>(t: &RawTable<K, V>, i: usize) -> u8 {
        unsafe { *t.ctrl.as_ptr().add(i) }
    }

    /// A map whose table has `2^k` buckets (`lo <= k < hi`) in the layout
    /// `RawTable::allocate` admits (`raw::checked_layout` and its offset), one
    /// full slot `index` in the first group, the other 15 bytes of that group
    /// EMPTY, every other control byte arbitrary (no fill), and `len` an
    /// arbitrary positive word.
    fn one_full_slot(lo: u32, hi: u32) -> (HashMap<u8, D>, usize, u8) {
        let k: u32 = kani::any();
        kani::assume(k >= lo && k < hi);
        let buckets = 1usize << k;
        let (layout, offset) = match raw::checked_layout(
            core::mem::size_of::<(u8, D)>(),
            core::mem::align_of::<(u8, D)>(),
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
        let mut map = HashMap::<u8, D>::with_hasher(RandomState::from_seed(0, 0));
        map.table.ctrl = unsafe { core::ptr::NonNull::new_unchecked(base.add(offset)) };
        map.table.mask = buckets - 1;
        let index: usize = kani::any();
        kani::assume(index < group::WIDTH && index < buckets);
        for i in 0..group::WIDTH {
            unsafe { *map.table.ctrl.as_ptr().add(i) = group::EMPTY };
        }
        let key: u8 = kani::any();
        let hash: u64 = kani::any();
        unsafe {
            map.table.slot(index).write((key, D(0)));
            map.table.set_control(index, raw::tag(hash));
        }
        let len: usize = kani::any();
        kani::assume(len > 0);
        map.table.len = Checked::new(len);
        kani::cover!(k >= 40, "at least 2^40 buckets");
        (map, index, key)
    }

    #[kani::proof]
    #[kani::unwind(17)]
    fn retire_into_iter_next_changes_len_and_slot_together() {
        let (map, index, key) = one_full_slot(2, RETIRE_K_LIMIT);
        let len = map.table.len.get();
        let buckets = map.table.mask + 1;
        let m = geometry::mirror(index, buckets);
        let j: usize = kani::any();
        kani::assume(j < buckets + group::WIDTH && j != index && j != m);
        let before = byte(&map.table, j);
        let mut it = map.into_iter();
        let item = it.next();
        assert!(matches!(&item, Some((k, _)) if *k == key));
        assert_eq!(it.table.len.get(), len - 1);
        assert_eq!(it.scan.remaining.get(), len - 1);
        assert_eq!(byte(&it.table, index), group::EMPTY);
        assert_eq!(byte(&it.table, m), group::EMPTY);
        assert_eq!(byte(&it.table, j), before);
        core::mem::forget(item);
        core::mem::forget(it);
    }

    #[kani::proof]
    #[kani::unwind(17)]
    fn retire_drain_next_changes_len_and_slot_together() {
        let (mut map, index, key) = one_full_slot(2, RETIRE_K_LIMIT);
        let len = map.table.len.get();
        let buckets = map.table.mask + 1;
        let m = geometry::mirror(index, buckets);
        let j: usize = kani::any();
        kani::assume(j < buckets + group::WIDTH && j != index && j != m);
        let before = byte(&map.table, j);
        let mut d = map.drain();
        let item = d.next();
        assert!(matches!(&item, Some((k, _)) if *k == key));
        assert_eq!(d.table.len.get(), len - 1);
        assert_eq!(d.scan.remaining.get(), len - 1);
        assert_eq!(byte(&d.table, index), group::EMPTY);
        assert_eq!(byte(&d.table, m), group::EMPTY);
        assert_eq!(byte(&d.table, j), before);
        core::mem::forget(item);
        core::mem::forget(d);
        core::mem::forget(map);
    }

    // `fold` with `len == 1`: one retire step, then the callback sees the
    // table state through the shared observation below.
    #[kani::proof]
    #[kani::unwind(17)]
    fn retire_into_iter_fold_changes_len_and_slot_together() {
        let (mut map, index, key) = one_full_slot(2, 5);
        map.table.len = Checked::new(1);
        let buckets = map.table.mask + 1;
        let m = geometry::mirror(index, buckets);
        let ctrl = map.table.ctrl;
        let it = map.into_iter();
        let seen = it.fold(0u32, |n, (k, v)| {
            assert_eq!(k, key);
            // Published before the callback: the slot and its mirror are EMPTY.
            assert_eq!(unsafe { *ctrl.as_ptr().add(index) }, group::EMPTY);
            assert_eq!(unsafe { *ctrl.as_ptr().add(m) }, group::EMPTY);
            drop(v);
            n + 1
        });
        assert_eq!(seen, 1);
    }

    // `Drain::fold` with `len == 1`: the same retire step as `IntoIter::fold`.
    #[kani::proof]
    #[kani::unwind(17)]
    fn retire_drain_fold_changes_len_and_slot_together() {
        let (mut map, index, key) = one_full_slot(2, 5);
        map.table.len = Checked::new(1);
        let buckets = map.table.mask + 1;
        let m = geometry::mirror(index, buckets);
        let ctrl = map.table.ctrl;
        let seen = map.drain().fold(0u32, |n, (k, v)| {
            assert_eq!(k, key);
            // Published before the callback: the slot and its mirror are EMPTY.
            assert_eq!(unsafe { *ctrl.as_ptr().add(index) }, group::EMPTY);
            assert_eq!(unsafe { *ctrl.as_ptr().add(m) }, group::EMPTY);
            drop(v);
            n + 1
        });
        assert_eq!(seen, 1);
        core::mem::forget(map);
    }
}
