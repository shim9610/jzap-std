//! Harnesses for the composition of the credit and allocation closures
//! (issue #16 unit 6, owner decisions 699434f and 07fe4e4; docs/premise-proofs.md,
//! "Composition of the credit and allocation closures"). Each runs a real
//! function that reaches the payload through a handle that existed before the
//! call, at sized payloads, and reads or writes the payload through it, so that
//! Kani checks the pointer operations of that function. No harness assumes
//! anything; `scripts/handle_closure.py` pins every item.
use super::*;
use crate::rc::Rc;

#[derive(Clone, Copy, PartialEq, kani::Arbitrary)]
#[repr(align(64))]
struct Wide(u8);

fn unique<T: Copy + PartialEq + kani::Arbitrary>() {
    let value: T = kani::any();
    let next: T = kani::any();
    let mut owner = Rc::<T>::try_new(value).ok().unwrap();
    // A second handle of either kind, or none.
    let choice: u8 = kani::any();
    let strong = if choice == 1 {
        Rc::try_clone(&owner).ok()
    } else {
        None
    };
    let weak = if choice == 2 {
        Rc::try_downgrade(&owner).ok()
    } else {
        None
    };
    let alias = strong.is_some() || weak.is_some();
    match Rc::get_mut(&mut owner) {
        Some(place) => {
            assert!(!alias && *place == value);
            *place = next;
            assert!(*owner == next);
            kani::cover!(true, "written through the unique handle");
        }
        None => assert!(alias && *owner == value),
    }
    if let Some(strong) = strong {
        assert!(*strong == value);
    }
    drop(weak);
}

// Strong::get_mut and Strong::as_ref of a block built by a constructor.
#[kani::proof]
fn handle_get_mut_writes_the_payload_place() {
    unique::<u64>();
    unique::<Wide>();
}

fn consume<T: Copy + PartialEq + kani::Arbitrary>() {
    let value: T = kani::any();
    let owner = Rc::<T>::try_new(value).ok().unwrap();
    let other = if kani::any() {
        Rc::try_clone(&owner).ok()
    } else {
        None
    };
    let weak = if kani::any() {
        Rc::try_downgrade(&owner).ok()
    } else {
        None
    };
    let shared = other.is_some();
    let out = if kani::any() {
        Rc::try_unwrap(owner).ok()
    } else {
        Rc::into_inner(owner)
    };
    assert!(out.is_some() != shared);
    if let Some(out) = out {
        assert!(out == value);
    }
    if let Some(other) = other {
        assert!(*other == value);
        // The last strong release destroys the payload (drop_slow).
        drop(other);
    }
    if let Some(weak) = weak {
        assert!(matches!(weak.try_upgrade(), Ok(None)));
    }
    kani::cover!(shared, "consumed with another strong handle");
}

// try_unwrap, into_inner and drop_slow read or destroy the payload in place.
#[kani::proof]
#[kani::unwind(3)]
fn handle_consuming_functions_read_the_payload_place() {
    consume::<u64>();
    consume::<Wide>();
}

// try_make_mut: the move branch copies the payload bytes from the old block.
#[kani::proof]
#[kani::unwind(3)]
fn handle_make_mut_moves_the_payload_bytes() {
    let value: u64 = kani::any();
    let mut owner = Rc::<u64>::try_new(value).ok().unwrap();
    let weak = Rc::try_downgrade(&owner).ok().unwrap();
    let out = Rc::try_make_mut(&mut owner).ok().unwrap();
    assert!(*out == value);
    *out = value.wrapping_add(1);
    assert!(*owner == value.wrapping_add(1));
    assert!(matches!(weak.try_upgrade(), Ok(None)));
    kani::cover!(true, "moved away from a weak handle");
}

// try_init_slice_in: the prefix driver writes every element of the new block.
#[kani::proof]
#[kani::unwind(4)]
fn handle_init_slice_writes_every_element() {
    let values: [u64; 2] = kani::any();
    let len = (kani::any::<u8>() % 3) as usize;
    let owner = Rc::<[u64]>::try_init_slice_in(len, Unmetered, |index, slot| {
        slot.write(values[index]).map_err(|_| ())
    })
    .ok()
    .unwrap();
    assert!(owner.len() == len);
    let mut index = 0;
    while index < len {
        assert!(owner.as_slice()[index] == values[index]);
        index += 1;
    }
    kani::cover!(len == 2, "two elements");
}

// Question B (owner decision of 2026-12-08): every library caller of `from_raw`
// rebuilds a handle of the same block through a cast. Each harness below runs
// the real cast and reads the payload through the new handle, so that Kani
// checks its place and extent.

// into_slice, try_into_array (accepted and refused, the length check), into_bytes.
#[kani::proof]
#[kani::unwind(4)]
fn handle_slice_casts_keep_the_payload_place() {
    let values: [u64; 2] = kani::any();
    let array = Rc::<[u64; 2]>::try_new(values).ok().unwrap();
    let slice = Rc::<[u64; 2]>::into_slice(array);
    assert!(
        slice.len() == 2 && slice.as_slice()[0] == values[0] && slice.as_slice()[1] == values[1]
    );
    let back = Rc::<[u64]>::try_into_array::<2>(slice).ok().unwrap();
    assert!(back[0] == values[0] && back[1] == values[1]);
    let short = Rc::<[u64]>::try_from_slice(&values[..1]).ok().unwrap();
    let short = Rc::<[u64]>::try_into_array::<2>(short).err().unwrap();
    assert!(short.len() == 1 && short.as_slice()[0] == values[0]);
    let text = Rc::<str>::try_from_str("ab").ok().unwrap();
    let bytes = Rc::<str>::into_bytes(text);
    assert!(bytes.len() == 2 && bytes.as_slice()[0] == b'a' && bytes.as_slice()[1] == b'b');
    kani::cover!(true, "every slice cast read back");
}

// The two assume_init: written through the uninitialized handle, read through the new one.
#[kani::proof]
#[kani::unwind(4)]
fn handle_assume_init_keeps_the_payload_place() {
    let value: u64 = kani::any();
    let mut uninit = Rc::<u64>::try_new_uninit().ok().unwrap();
    Rc::get_mut(&mut uninit).unwrap().write(value);
    let init = unsafe { Rc::<core::mem::MaybeUninit<u64>>::assume_init(uninit) };
    assert!(*init == value);
    let values: [u64; 2] = kani::any();
    let mut slots = Rc::<[u64]>::try_new_uninit_slice(2).ok().unwrap();
    let place = Rc::get_mut(&mut slots).unwrap();
    place[0].write(values[0]);
    place[1].write(values[1]);
    let slice = unsafe { Rc::<[core::mem::MaybeUninit<u64>]>::assume_init(slots) };
    assert!(
        slice.len() == 2 && slice.as_slice()[0] == values[0] && slice.as_slice()[1] == values[1]
    );
    // try_default of a slice: an empty uninit slice through the slice assume_init.
    let empty = <Rc<[u64]> as crate::TryDefault>::try_default()
        .ok()
        .unwrap();
    assert!(empty.len() == 0 && Rc::strong_count(&empty) == 1 && Rc::weak_count(&empty) == 0);
    kani::cover!(true, "both assume_init read back");
}

// downcast and the three Rc macros; decrement_strong_count on a raw credit.
#[kani::proof]
#[kani::unwind(3)]
fn handle_unsizing_and_raw_casts_keep_the_payload_place() {
    let value: u64 = kani::any();
    let owner = Rc::<u64>::try_new(value).ok().unwrap();
    let weak = Rc::try_downgrade(&owner).ok().unwrap();
    let any: Rc<dyn core::any::Any> = crate::rc_unsize!(owner => dyn core::any::Any);
    assert!(*any.as_ref().downcast_ref::<u64>().unwrap() == value);
    let any_weak: crate::rc::Weak<dyn core::any::Any> =
        crate::rc_weak_unsize!(weak => dyn core::any::Any);
    let upgraded = any_weak.try_upgrade().ok().unwrap().unwrap();
    assert!(*upgraded.as_ref().downcast_ref::<u64>().unwrap() == value);
    drop(upgraded);
    let any = Rc::<dyn core::any::Any>::downcast::<u8>(any).err().unwrap();
    let back = Rc::<dyn core::any::Any>::downcast::<u64>(any).ok().unwrap();
    assert!(*back == value);
    let raw = Rc::into_raw(Rc::try_clone(&back).ok().unwrap());
    unsafe { Rc::<u64>::decrement_strong_count(raw) };
    assert!(*back == value && Rc::strong_count(&back) == 1);
    let pinned = Rc::into_pin(back);
    let pinned = crate::pin_rc_unsize!(pinned => dyn core::any::Any);
    assert!(*pinned.as_ref().get_ref().downcast_ref::<u64>().unwrap() == value);
    kani::cover!(
        true,
        "downcast, the three macros and the raw credit read back"
    );
}
