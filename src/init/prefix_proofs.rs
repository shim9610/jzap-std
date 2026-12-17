use super::*;
#[kani::proof]
fn every_word_leaf_index_and_normalized_reply() {
    let index: usize = kani::any();
    let mode: u8 = kani::any();
    kani::assume(mode < 4);
    let mut seen = false;
    let mut backing = 0u8;
    let mut callback = |actual: usize, slot: &mut InitSlot<'_, ()>| {
        assert!(actual == index);
        seen = true;
        if mode == 0 {
            return Err(17u8);
        }
        if mode != 2 {
            assert!(slot.write(()).is_ok());
        }
        if mode == 3 {
            return Err(17u8);
        }
        Ok(())
    };
    let result = unsafe {
        initialize_one(
            NonNull::from(&mut backing).cast::<()>(),
            index,
            &mut callback,
        )
    };
    assert!(seen && backing == 0);
    match mode {
        0 | 3 => assert!(matches!(result, Err(InitError::Initialize(17)))),
        1 => assert!(result.is_ok()),
        _ => assert!(matches!(
            result,
            Err(InitError::Storage(Error::Uninitialized))
        )),
    }
}
#[kani::proof]
#[kani::unwind(5)]
fn cleanup_owns_exactly_the_completed_prefix_and_current_slot() {
    use core::{cell::Cell, mem::MaybeUninit};
    struct Value<'a> {
        id: u8,
        dropped: &'a Cell<u8>,
    }
    impl Drop for Value<'_> {
        fn drop(&mut self) {
            assert!(self.id < 3);
            let bit = 1u8 << self.id;
            assert!(self.dropped.get() & bit == 0);
            self.dropped.set(self.dropped.get() | bit);
        }
    }
    let length: usize = kani::any();
    kani::assume(length <= 3);
    let fail_at: usize = kani::any();
    let mode: u8 = kani::any();
    kani::assume(mode < 3);
    let dropped = Cell::new(0);
    let mut storage: [MaybeUninit<Value<'_>>; 3] = [const { MaybeUninit::uninit() }; 3];
    let ptr = NonNull::from(&mut storage).cast::<Value<'_>>();
    let result = unsafe {
        initialize(ptr, length, &mut |index, slot| {
            if index == fail_at && mode == 0 {
                return Err(19u8);
            }
            if index == fail_at && mode == 1 {
                return Ok(());
            }
            assert!(
                slot.write(Value {
                    id: index as u8,
                    dropped: &dropped
                })
                .is_ok()
            );
            if index == fail_at {
                return Err(19u8);
            }
            Ok(())
        })
    };
    let completed = if fail_at < length {
        assert!(result.is_err());
        if mode == 1 {
            assert!(matches!(
                result,
                Err(InitError::Storage(Error::Uninitialized))
            ));
        } else {
            assert!(matches!(result, Err(InitError::Initialize(19))));
        }
        fail_at + usize::from(mode == 2)
    } else {
        assert!(result.is_ok() && dropped.get() == 0);
        for i in 0..length {
            assert!(unsafe { ptr.as_ptr().add(i).as_ref().unwrap() }.id == i as u8);
        }
        unsafe {
            core::ptr::drop_in_place(core::ptr::slice_from_raw_parts_mut(ptr.as_ptr(), length));
        }
        length
    };
    assert!(dropped.get() == (1u8 << completed) - 1);
}

// Issue #16, Prefix as an owner (owner decision 8ade2a6, coordinator acceptance 1a of
// 2026-12-17): the literal, the state store and the lend of the state to the driver run in
// prefix::initialize over a real local array; default Kani checks, initialization tracked by
// read-back (-Z uninit-checks not used; reads of uninitialized memory are not instrumented).
#[repr(align(64))]
#[derive(Clone, Copy, PartialEq)]
struct Wide([u8; 64]);
impl kani::Arbitrary for Wide {
    fn any() -> Self {
        Wide(kani::any())
    }
}
fn prefix_case<T: kani::Arbitrary + Copy + PartialEq, const LENGTH: usize>() {
    use core::mem::MaybeUninit;
    let values: [T; 3] = kani::any();
    let fail_at: usize = kani::any();
    let mut storage: [MaybeUninit<T>; 3] = [const { MaybeUninit::uninit() }; 3];
    let ptr = NonNull::from(&mut storage).cast::<T>();
    let result = unsafe {
        initialize(ptr, LENGTH, &mut |index, slot| {
            if index == fail_at {
                return Err(());
            }
            slot.write(values[index]).map_err(|_| ())
        })
    };
    assert!(result.is_ok() == (fail_at >= LENGTH));
    if result.is_ok() {
        // The Ok postcondition: every one of the `LENGTH` elements holds its written value.
        for i in 0..LENGTH {
            assert!(unsafe { storage[i].assume_init_read() } == values[i]);
        }
    }
}
// Every length up to the storage of 3, each a constant so every loop has a fixed bound.
fn prefix_lengths<T: kani::Arbitrary + Copy + PartialEq>() {
    prefix_case::<T, 0>();
    prefix_case::<T, 1>();
    prefix_case::<T, 2>();
    prefix_case::<T, 3>();
}
#[kani::proof]
fn closure_prefix_initializes_exactly_length_elements_at_every_type() {
    prefix_lengths::<()>();
    prefix_lengths::<u8>();
    prefix_lengths::<u64>();
    prefix_lengths::<[u64; 200]>();
    prefix_lengths::<Wide>();
}
