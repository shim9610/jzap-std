//! Closure harnesses for the allocation guard of the shared constructors
//! (issue #16 unit 6, owner decision on question 2 of 2026-12-08;
//! docs/premise-proofs.md, "Allocation as an owner").
//!
//! `Allocation<C, P>` has one literal and no writer. The first harnesses show
//! its invariant for every value layout; the others run the real constructors
//! that hold a fresh guard, at sized payloads and on Kani's allocator, so that
//! every pointer operation of those functions is checked by Kani. No harness
//! assumes anything; `scripts/allocation_closure.py` pins every item.
use super::*;
use crate::rc::Rc;

#[derive(Clone, Copy, PartialEq, kani::Arbitrary)]
#[repr(align(64))]
struct Wide(u8);

#[derive(Clone, Copy, PartialEq, kani::Arbitrary)]
struct Triple(u64, u64, u64);

fn same<T: PartialEq>(left: &[T], right: &[T]) -> bool {
    if left.len() != right.len() {
        return false;
    }
    let mut index = 0;
    while index < left.len() {
        if left[index] != right[index] {
            return false;
        }
        index += 1;
    }
    true
}

// The invariant of a guard made for `value`: the fields are the checked
// extension of the header layout, the payload lies behind the header inside
// the allocation at an offset aligned for it, and `data` is that place.
fn invariant<C: Counter, P: SharedPolicy>(a: &Allocation<C, P>, value: Layout) {
    assert!(allocation_layout::<C, P>(value) == Ok((a.layout, a.offset)));
    let header = Layout::new::<Control<C, P, ()>>();
    assert!(header.size() <= a.offset && a.offset <= a.layout.size());
    assert!(a.layout.size() - a.offset >= value.size());
    assert!(a.offset % value.align() == 0);
    assert!(a.layout.align() >= value.align() && a.layout.align() >= header.align());
}

// Every valid value layout, the Rc header. Dropping the guard hands exactly
// (ptr, layout) back to the allocator, which Kani checks against the allocation.
#[kani::proof]
fn allocation_new_establishes_the_invariant_for_every_layout() {
    let size: usize = kani::any();
    let align: usize = kani::any();
    let Ok(value) = Layout::from_size_align(size, align) else {
        return;
    };
    match Allocation::<LocalCount, Unmetered>::new(value, Unmetered, 1, kani::any()) {
        Ok(a) => {
            invariant(&a, value);
            kani::cover!(size > 64 && align > 8, "a large aligned payload");
            drop(a);
        }
        Err(error) => {
            assert!(error == Error::Layout);
            kani::cover!(true, "a layout whose extension is refused");
        }
    }
}

// Allocation::data at every size below 2^16 and every alignment up to 4096
// (CBMC bounds a pointer offset, so the sizes are a u16 here): the place is
// the base plus the offset, and the whole payload range can be written.
#[kani::proof]
fn allocation_data_is_the_payload_place() {
    let size = kani::any::<u16>() as usize;
    let align = 1usize << (kani::any::<u8>() % 13);
    let Ok(value) = Layout::from_size_align(size, align) else {
        return;
    };
    let a = Allocation::<LocalCount, Unmetered>::new(value, Unmetered, 1, false)
        .ok()
        .unwrap();
    invariant(&a, value);
    assert!(a.data().addr() == a.ptr.as_ptr().addr() + a.offset);
    if size > 0 {
        unsafe {
            a.data().write(1);
            a.data().add(size - 1).write(2);
        }
        kani::cover!(
            size > 4096 && align == 4096,
            "a page-aligned payload written at both ends"
        );
    }
    drop(a);
}

// The same with the wider header of a metered policy and the atomic counter.
#[kani::proof]
fn allocation_new_establishes_the_invariant_under_a_metered_header() {
    let size: usize = kani::any();
    let align: usize = kani::any();
    let Ok(value) = Layout::from_size_align(size, align) else {
        return;
    };
    let ledger = crate::budget::MemoryBudget::new(kani::any());
    let policy = Budget::Limited(&ledger);
    match Allocation::<count::AtomicCount, Budget<'_>>::new(value, policy, 1, false) {
        Ok(a) => {
            invariant(&a, value);
            assert!(ledger.occupied() == a.layout.size());
            kani::cover!(size > 0, "a charged allocation");
            drop(a);
        }
        Err(_) => {
            kani::cover!(true, "refused by the layout or the ledger");
        }
    }
    assert!(ledger.occupied() == 0);
}

fn sized<T: Copy + PartialEq + kani::Arbitrary>() {
    let value: T = kani::any();
    let owner = Rc::<T>::try_new_in(value, Unmetered).ok().unwrap();
    assert!(*owner == value);
    drop(owner);
    let owner = Rc::<T>::try_new_with_in(Unmetered, || Ok::<T, ()>(value))
        .ok()
        .unwrap();
    assert!(*owner == value);
}

// try_new_in and try_init_in: the payload is written at its place and read back.
#[kani::proof]
#[kani::unwind(5)]
fn allocation_sized_constructors_place_the_payload() {
    sized::<u8>();
    sized::<u64>();
    sized::<Triple>();
    sized::<Wide>();
    kani::cover!(true, "four payload types placed");
}

// The constructors whose payload is not written by the constructor, and the
// cyclic ones, which forget the guard and keep the block by a weak credit.
#[kani::proof]
#[kani::unwind(4)]
fn allocation_unwritten_and_cyclic_constructors_place_the_payload() {
    let zeroed = Rc::<u64>::try_new_zeroed().ok().unwrap();
    assert!(unsafe { zeroed.as_ref().assume_init() } == 0);
    let slice = Rc::<[u64]>::try_new_zeroed_slice(2).ok().unwrap();
    assert!(slice.len() == 2 && unsafe { slice.as_slice()[1].assume_init() } == 0);
    drop(Rc::<[u64]>::try_new_uninit_slice(2).ok().unwrap());
    let value: u64 = kani::any();
    let owner = Rc::<u64>::try_new_cyclic(|_| Ok::<u64, ()>(value))
        .ok()
        .unwrap();
    assert!(*owner == value);
    let owner =
        Rc::<u64>::try_init_cyclic_in(Unmetered, |_, slot| slot.write(value).map_err(|_| ()))
            .ok()
            .unwrap();
    assert!(*owner == value);
    kani::cover!(true, "zeroed, uninit and cyclic constructors returned");
}

fn cloned<T: Copy + PartialEq + kani::Arbitrary + TryClone>() {
    let value: T = kani::any();
    let owner = Rc::<T>::try_from_ref(&value).ok().unwrap();
    assert!(*owner == value);
    let copy = Rc::try_clone_payload_with(&owner, Unmetered).ok().unwrap();
    assert!(*copy == value && !Rc::ptr_eq(&owner, &copy));
    // The clone branch of try_make_mut: a second strong handle keeps the old block.
    let mut alias = Rc::try_clone(&owner).ok().unwrap();
    let out = Rc::try_make_mut(&mut alias).ok().unwrap();
    assert!(*out == value);
    assert!(!Rc::ptr_eq(&owner, &alias) && *owner == value);
}

// try_from_ref_in, try_clone_payload_with and try_make_mut: `control` and
// `clone_into` on the fresh guard's pointer.
#[kani::proof]
#[kani::unwind(3)]
fn allocation_cloning_constructors_place_the_payload() {
    cloned::<u8>();
    cloned::<u64>();
    kani::cover!(true, "two payload types cloned");
}

fn slices<T: Copy + PartialEq + kani::Arbitrary + TryClone>() {
    let values: [T; 2] = kani::any();
    let len = (kani::any::<u8>() % 3) as usize;
    let source = &values[..len];
    let copied = Rc::<[T]>::try_copy_from_slice(source).ok().unwrap();
    assert!(same(copied.as_slice(), source));
    let cloned = Rc::<[T]>::try_from_slice(source).ok().unwrap();
    assert!(same(cloned.as_slice(), source));
    let mut vector = crate::vec::Vec::<T>::new();
    let mut standard = alloc::vec::Vec::<T>::new();
    for value in source {
        assert!(vector.try_push(*value).is_ok());
        standard.push(*value);
    }
    let moved = Rc::<[T]>::try_from_vec_in(vector).ok().unwrap();
    assert!(same(moved.as_slice(), source));
    let adopted = Rc::<[T]>::try_from_std_vec(standard).ok().unwrap();
    assert!(same(adopted.as_slice(), source));
    kani::cover!(len == 2, "two elements");
    kani::cover!(len == 0, "an empty slice");
}

// The slice constructors at every length up to two and every content.
#[kani::proof]
#[kani::unwind(4)]
fn allocation_slice_constructors_place_every_element_u64() {
    slices::<u64>();
}

#[kani::proof]
#[kani::unwind(4)]
fn allocation_slice_constructors_place_every_element_u8() {
    slices::<u8>();
}

// str and CStr: the byte copies of their `clone_into` and their `control`.
#[kani::proof]
#[kani::unwind(5)]
fn allocation_text_constructors_place_every_byte() {
    let text = if kani::any() { "ab" } else { "" };
    let owner = Rc::<str>::try_from_str(text).ok().unwrap();
    assert!(same(owner.as_bytes(), text.as_bytes()));
    let source = core::ffi::CStr::from_bytes_with_nul(b"ab\0").ok().unwrap();
    let terminated = Rc::<core::ffi::CStr>::try_from_ref(source).ok().unwrap();
    assert!(same(terminated.as_ref().to_bytes_with_nul(), b"ab\0"));
    kani::cover!(text.len() == 2, "a non-empty str");
}

// try_from_box_with: `control_from_value` on the fresh pointer and the byte
// copy out of the Box, for a sized and a slice payload.
#[kani::proof]
#[kani::unwind(5)]
fn allocation_box_conversion_places_the_payload() {
    let value: u64 = kani::any();
    let boxed = crate::boxed::Box::try_new(value).ok().unwrap();
    let owner = Rc::<u64>::try_from_box_with(boxed, Unmetered).ok().unwrap();
    assert!(*owner == value);
    let values: [u64; 2] = kani::any();
    let boxed = crate::boxed::Box::<[u64]>::try_copy_from_slice(&values)
        .ok()
        .unwrap();
    let owner = Rc::<[u64]>::try_from_box_with(boxed, Unmetered)
        .ok()
        .unwrap();
    assert!(same(owner.as_slice(), &values));
    kani::cover!(true, "a sized and a slice Box converted");
}

// The native shapes (std only): the byte copy and `control` of the
// `native_shape` macro for OsStr and Path.
#[cfg(feature = "std")]
#[kani::proof]
#[kani::unwind(5)]
fn allocation_native_shape_constructors_place_every_byte() {
    let text = if kani::any() { "ab" } else { "" };
    let source = std::ffi::OsStr::new(text);
    let owner = Rc::<std::ffi::OsStr>::try_from_ref(source).ok().unwrap();
    assert!(same(owner.as_ref().as_encoded_bytes(), text.as_bytes()));
    let path = std::path::Path::new(text);
    let owner = Rc::<std::path::Path>::try_from_ref(path).ok().unwrap();
    assert!(same(
        owner.as_ref().as_os_str().as_encoded_bytes(),
        text.as_bytes()
    ));
    kani::cover!(text.len() == 2, "a non-empty native string");
}
