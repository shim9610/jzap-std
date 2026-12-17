//! Direct checks of the actual slot ownership handoff.
use super::*;
use core::{cell::Cell, mem::MaybeUninit};

#[kani::proof]
fn finish_transfers_exactly_one_owned_value() {
    struct Value<'a>(&'a Cell<usize>);
    impl Drop for Value<'_> {
        fn drop(&mut self) {
            self.0.set(self.0.get() + 1);
        }
    }
    let drops = Cell::new(0usize);
    let mut storage = MaybeUninit::<Value<'_>>::uninit();
    // SAFETY: uniquely borrowed aligned local storage, initially unwritten.
    let mut slot = unsafe { InitSlot::new(NonNull::from(&mut storage).cast()) };
    let write: bool = kani::any();
    if write {
        assert!(slot.write(Value(&drops)).is_ok());
    }
    let result = slot.finish();
    assert!(result.is_ok() == write);
    assert!(drops.get() == 0);
    if write {
        // SAFETY: successful finish transferred the initialized value to storage.
        drop(unsafe { storage.assume_init() });
    }
    assert!(drops.get() == usize::from(write));
}

// Issue #16, InitSlot as an owner over a caller-supplied pointer (owner decision 8ade2a6,
// coordinator acceptance 1a of 2026-12-17). Default Kani checks on real local storage: the
// slot is built only over a `MaybeUninit` local, so its pointer is valid by construction and
// no assumption about it is stated. Initialization is tracked by explicit assertions (read-back
// after a write or finish, a drop-counting element); -Z uninit-checks is not used (it does not
// compile on this crate, docs/verification/memory-proof/README.md), so reads of uninitialized
// memory are not instrumented by this proof.
#[repr(align(64))]
#[derive(Clone, Copy, PartialEq)]
struct Wide([u8; 64]);
impl kani::Arbitrary for Wide {
    fn any() -> Self {
        Wide(kani::any())
    }
}
/// The slot of the owner closure: the literal of `InitSlot::new` over a local's storage.
fn closure_slot<T>(storage: &mut MaybeUninit<T>) -> InitSlot<'_, T> {
    // SAFETY: a uniquely borrowed, aligned, unwritten local.
    unsafe { InitSlot::new(NonNull::from(storage).cast()) }
}
fn slot_case<T: kani::Arbitrary + Copy + PartialEq>() {
    let mut storage = MaybeUninit::<T>::uninit();
    let mut slot = closure_slot(&mut storage);
    let value: T = kani::any();
    let written: bool = kani::any();
    if written {
        assert!(slot.write(value).is_ok());
        assert!(slot.get() == Some(&value));
        // A second write is refused and leaves the first value.
        assert!(slot.write(kani::any()).is_err());
        assert!(slot.get() == Some(&value));
    } else {
        assert!(slot.get().is_none());
    }
    if kani::any() {
        assert!(slot.finish().is_ok() == written);
        if written {
            // SAFETY: a successful finish left the written value in the storage.
            assert!(unsafe { storage.assume_init_read() } == value);
        }
    } else {
        drop(slot);
    }
}
#[kani::proof]
fn closure_slot_bodies_preserve_the_invariant_at_every_type() {
    slot_case::<()>();
    slot_case::<u8>();
    slot_case::<u64>();
    slot_case::<[u64; 200]>();
    slot_case::<Wide>();
}
#[derive(Debug)]
struct Counted<'a> {
    id: u8,
    dropped: &'a Cell<u8>,
}
impl Drop for Counted<'_> {
    fn drop(&mut self) {
        // Each value is dropped exactly once, and only a written one (its id is in range).
        assert!(self.id < 8);
        let bit = 1u8 << self.id;
        assert!(self.dropped.get() & bit == 0);
        self.dropped.set(self.dropped.get() | bit);
    }
}
#[kani::proof]
fn closure_slot_drops_each_written_value_exactly_once() {
    let dropped = Cell::new(0u8);
    let mut storage = MaybeUninit::<Counted<'_>>::uninit();
    let mut slot = closure_slot(&mut storage);
    let written: bool = kani::any();
    if written {
        assert!(
            slot.write(Counted {
                id: 0,
                dropped: &dropped
            })
            .is_ok()
        );
        assert!(slot.get().map(|value| value.id) == Some(0));
    }
    if kani::any() {
        assert!(slot.finish().is_ok() == written);
        assert!(dropped.get() == 0);
        if written {
            // SAFETY: a successful finish left the written value in the storage.
            drop(unsafe { storage.assume_init() });
        }
    } else {
        // Dropping the slot drops exactly the written value, and nothing when unwritten.
        drop(slot);
    }
    assert!(dropped.get() == u8::from(written));
}
#[kani::proof]
#[kani::unwind(5)]
fn closure_try_init_array_owns_exactly_the_written_elements() {
    let dropped = Cell::new(0u8);
    let fail_at: usize = kani::any();
    let mode: u8 = kani::any();
    kani::assume(mode < 3);
    let mut storage = MaybeUninit::<[Counted<'_>; 3]>::uninit();
    let mut slot = closure_slot(&mut storage);
    let result = slot.try_init_array(|index, element| {
        if index == fail_at && mode == 0 {
            return Err(7u8);
        }
        if index == fail_at && mode == 1 {
            return Ok(());
        }
        assert!(
            element
                .write(Counted {
                    id: index as u8,
                    dropped: &dropped
                })
                .is_ok()
        );
        if index == fail_at {
            return Err(7u8);
        }
        Ok(())
    });
    if fail_at < 3 {
        // Refused: every completed element and the current written one are dropped once.
        assert!(result.is_err() && slot.get().is_none());
        let completed = fail_at + usize::from(mode == 2);
        assert!(dropped.get() == (1u8 << completed) - 1);
        drop(slot);
        assert!(dropped.get() == (1u8 << completed) - 1);
    } else {
        assert!(result.is_ok() && dropped.get() == 0);
        assert!(
            slot.get()
                .map(|values| [values[0].id, values[1].id, values[2].id])
                == Some([0, 1, 2])
        );
        // A second initialization of an initialized parent is refused.
        assert!(slot.try_init_array(|_, _| Ok::<(), u8>(())).is_err());
        drop(slot);
        assert!(dropped.get() == 0b111);
    }
}
fn array_case<T: kani::Arbitrary + Copy + PartialEq>() {
    let values: [T; 2] = kani::any();
    let mut storage = MaybeUninit::<[T; 2]>::uninit();
    let mut slot = closure_slot(&mut storage);
    let result = slot.try_init_array(|index, element| element.write(values[index]).map_err(|_| ()));
    assert!(result.is_ok() && slot.get() == Some(&values));
    assert!(slot.finish().is_ok());
    // SAFETY: a successful finish left both elements in the storage.
    assert!(unsafe { storage.assume_init_read() } == values);
}
#[kani::proof]
fn closure_try_init_array_reads_back_at_every_type() {
    array_case::<()>();
    array_case::<u8>();
    array_case::<u64>();
    array_case::<[u64; 200]>();
    array_case::<Wide>();
}
