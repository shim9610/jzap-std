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
