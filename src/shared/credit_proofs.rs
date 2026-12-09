//! Credit closure harnesses for `Rc` (issue #16 unit 6, owner decision 1 of
//! 2026-12-08; docs/premise-proofs.md, "Pinned credit induction").
//!
//! Each harness runs real product functions at `C = LocalCount` and checks that
//! the two counter words of a block move by exactly the handles the function
//! creates or retires. A block that exists before the function comes from a
//! fixture helper below, which gives it arbitrary words of its phase; the
//! helpers are the only places that assume anything, and
//! `scripts/credit_closure.py` pins their text.
use super::*;
use crate::rc::Rc;
use count::MAX_COUNT;

type RcWeak<T> = crate::rc::Weak<T>;
type Header<P, T> = NonNull<Control<LocalCount, P, T>>;

fn words<T: ?Sized, P: SharedPolicy>(ptr: Header<P, T>) -> (usize, usize) {
    let (strong, weak) = unsafe { counts(ptr) };
    (strong.load(), weak.load())
}

fn set_words<T: ?Sized, P: SharedPolicy>(ptr: Header<P, T>, strong: usize, weak: usize) {
    unsafe {
        core::ptr::addr_of_mut!((*ptr.as_ptr()).strong).write(LocalCount::new(strong));
        core::ptr::addr_of_mut!((*ptr.as_ptr()).weak).write(LocalCount::new(weak));
    }
}

// Fixture: the block of a live `Rc` handle with arbitrary words of the live
// phase. The strong word counts this handle and any other strong credit; the
// weak word counts the implicit weak and any `Weak` handle.
fn credit_live<T: ?Sized, P: SharedPolicy>(owner: &Rc<T, P>) -> (usize, usize) {
    let strong: usize = kani::any();
    let weak: usize = kani::any();
    kani::assume(1 <= strong && strong <= MAX_COUNT && 1 <= weak && weak <= MAX_COUNT);
    set_words(owner.ptr, strong, weak);
    (strong, weak)
}

// Fixture: a `Weak` handle of a live block. The weak word counts the implicit
// weak and this handle at least.
fn credit_live_weak<T: ?Sized>(owner: &Rc<T>) -> (RcWeak<T>, usize, usize) {
    let held = Rc::try_downgrade(owner).ok().unwrap();
    let strong: usize = kani::any();
    let weak: usize = kani::any();
    kani::assume(1 <= strong && strong <= MAX_COUNT && 2 <= weak && weak <= MAX_COUNT);
    set_words(owner.ptr, strong, weak);
    (held, strong, weak)
}

// Fixture: a `Weak` handle of a retired block (no strong credit, payload
// destroyed). The weak word counts this handle and any other `Weak`.
fn credit_dead() -> (RcWeak<u64>, Header<Unmetered, u64>, usize) {
    let owner = Rc::<u64>::try_new(kani::any()).ok().unwrap();
    let held = Rc::try_downgrade(&owner).ok().unwrap();
    let ptr = owner.ptr;
    drop(owner);
    let weak: usize = kani::any();
    kani::assume(1 <= weak && weak <= MAX_COUNT);
    set_words(ptr, 0, weak);
    (held, ptr, weak)
}

fn fresh<T: ?Sized, P: SharedPolicy>(owner: Rc<T, P>) {
    assert!(words(owner.ptr) == (1, 1));
    drop(owner);
}

// The one header literal: the strong word is the argument (or the retired
// word of a metered cyclic construction), the weak word is one credit.
#[kani::proof]
fn credit_allocation_new_writes_the_given_words() {
    let strong: usize = kani::any();
    let layout = Layout::new::<u64>();
    let a = Allocation::<LocalCount, Unmetered>::new(layout, Unmetered, strong, kani::any())
        .ok()
        .unwrap();
    assert!(words(a.ptr.cast::<Control<LocalCount, Unmetered, ()>>()) == (strong, 1));
    drop(a);
    let ledger = crate::budget::MemoryBudget::new(4096);
    let policy = Budget::Limited(&ledger);
    let a = Allocation::<LocalCount, Budget<'_>>::new(layout, policy, strong, false)
        .ok()
        .unwrap();
    let expected = if strong == 0 {
        count::retired_state(a.layout.size())
    } else {
        strong
    };
    assert!(words(a.ptr.cast::<Control<LocalCount, Budget<'_>, ()>>()) == (expected, 1));
    drop(a);
    assert!(ledger.occupied() == 0);
    kani::cover!(strong == 0, "a metered cyclic header");
}

// The sized constructors: one strong handle, word 1, and the implicit weak.
#[kani::proof]
#[kani::unwind(3)]
fn credit_sized_constructors_start_with_one_strong_credit() {
    fresh(Rc::<u64>::try_new(kani::any()).ok().unwrap());
    fresh(Rc::<u64>::try_new_in(kani::any(), Unmetered).ok().unwrap());
    fresh(
        Rc::<u64>::try_new_with_in(Unmetered, || Ok::<u64, ()>(kani::any()))
            .ok()
            .unwrap(),
    );
    fresh(Rc::<u64>::try_new_uninit().ok().unwrap());
    let zeroed = Rc::<u64>::try_new_zeroed().ok().unwrap();
    assert!(words(zeroed.ptr) == (1, 1));
    // The typed transfer keeps the credit and the words.
    let value = unsafe { Rc::<core::mem::MaybeUninit<u64>>::assume_init(zeroed) };
    assert!(words(value.ptr) == (1, 1) && *value == 0);
    drop(value);
    // A refused initializer returns no handle; the guard frees the block.
    assert!(Rc::<u64>::try_new_with_in(Unmetered, || Err::<u64, ()>(())).is_err());
    let source = Rc::<u64>::try_new(kani::any()).ok().unwrap();
    let (strong, weak) = credit_live(&source);
    fresh(Rc::try_clone_payload_with(&source, Unmetered).ok().unwrap());
    fresh(Rc::<u64>::try_from_ref(&*source).ok().unwrap());
    assert!(words(source.ptr) == (strong, weak));
    core::mem::forget(source);
    kani::cover!(true, "every sized constructor returned");
}

// The slice and str constructors of src/shared/value.rs and convert.rs.
#[kani::proof]
#[kani::unwind(4)]
fn credit_slice_constructors_start_with_one_strong_credit() {
    let values: [u64; 2] = kani::any();
    fresh(Rc::<[u64]>::try_from_slice(&values).ok().unwrap());
    fresh(Rc::<[u64]>::try_copy_from_slice(&values).ok().unwrap());
    fresh(Rc::<[u64]>::try_new_uninit_slice(2).ok().unwrap());
    let zeroed = Rc::<[u64]>::try_new_zeroed_slice(2).ok().unwrap();
    let slice = unsafe { Rc::<[core::mem::MaybeUninit<u64>]>::assume_init(zeroed) };
    assert!(words(slice.ptr) == (1, 1) && slice.len() == 2);
    drop(slice);
    fresh(
        Rc::<[u64]>::try_init_slice_in(2, Unmetered, |index, slot| {
            slot.write(values[index]).map_err(|_| ())
        })
        .ok()
        .unwrap(),
    );
    kani::cover!(true, "every slice constructor returned");
}

#[kani::proof]
#[kani::unwind(4)]
fn credit_converting_constructors_start_with_one_strong_credit() {
    let values: [u64; 2] = kani::any();
    // try_from_array is try_new_in of the array and the typed transfer into_slice.
    let slice = Rc::<[u64]>::try_from_array(values).ok().unwrap();
    assert!(words(slice.ptr) == (1, 1));
    // try_into_array transfers the handle back, or returns it.
    let array = Rc::<[u64]>::try_into_array::<2>(slice).ok().unwrap();
    assert!(words(array.ptr) == (1, 1));
    let slice = Rc::<[u64; 2]>::into_slice(array);
    let refused = Rc::<[u64]>::try_into_array::<3>(slice).err().unwrap();
    fresh(refused);
    fresh(Rc::<str>::try_from_str("ab").ok().unwrap());
    let text = Rc::<str>::try_from_str("ab").ok().unwrap();
    let bytes = Rc::<str>::into_bytes(text);
    assert!(words(bytes.ptr) == (1, 1) && bytes.len() == 2);
    drop(bytes);
    let boxed = crate::boxed::Box::try_new(kani::any::<u64>()).ok().unwrap();
    fresh(Rc::<u64>::try_from_box_with(boxed, Unmetered).ok().unwrap());
    kani::cover!(true, "every conversion returned");
}

#[kani::proof]
#[kani::unwind(4)]
fn credit_vector_constructors_start_with_one_strong_credit() {
    let mut vector = crate::vec::Vec::<u64>::new();
    assert!(vector.try_push(kani::any()).is_ok());
    fresh(Rc::<[u64]>::try_from_vec_in(vector).ok().unwrap());
    let mut standard = alloc::vec::Vec::<u64>::new();
    standard.push(kani::any());
    fresh(Rc::<[u64]>::try_from_std_vec(standard).ok().unwrap());
    kani::cover!(true, "both vector conversions returned");
}

// Strong::try_clone and Strong::try_downgrade: one word, by one, or refused.
#[kani::proof]
fn credit_clone_and_downgrade_add_one_credit() {
    let owner = Rc::<u64>::try_new(kani::any()).ok().unwrap();
    let (strong, weak) = credit_live(&owner);
    match Rc::try_clone(&owner) {
        Ok(second) => {
            assert!(strong < MAX_COUNT && words(owner.ptr) == (strong + 1, weak));
            assert!(Rc::ptr_eq(&owner, &second));
            kani::cover!(true, "a second strong handle");
            // Retire the second handle: the word is back.
            drop(second);
            assert!(words(owner.ptr) == (strong, weak));
        }
        Err(_) => assert!(strong == MAX_COUNT && words(owner.ptr) == (strong, weak)),
    }
    match Rc::try_downgrade(&owner) {
        Ok(second) => {
            assert!(weak < MAX_COUNT && words(owner.ptr) == (strong, weak + 1));
            kani::cover!(true, "a weak handle");
            drop(second);
            assert!(words(owner.ptr) == (strong, weak));
        }
        Err(_) => assert!(weak == MAX_COUNT && words(owner.ptr) == (strong, weak)),
    }
    core::mem::forget(owner);
}

// Strong::drop (and drop_slow, WeakRelease::drop): one strong credit less; the
// last one retires the payload and releases the implicit weak.
#[kani::proof]
fn credit_drop_releases_one_strong_credit() {
    let owner = Rc::<u64>::try_new(kani::any()).ok().unwrap();
    let (strong, weak) = credit_live(&owner);
    let ptr = owner.ptr;
    drop(owner);
    if strong > 1 {
        assert!(words(ptr) == (strong - 1, weak));
        kani::cover!(true, "another strong credit remains");
    } else if weak > 1 {
        assert!(words(ptr) == (0, weak - 1));
        kani::cover!(true, "retired, kept by a weak handle");
    } else {
        kani::cover!(true, "retired and freed");
    }
}

// The same under a metered policy: retirement stores the layout in the strong
// word, and the last weak credit refunds exactly those bytes.
#[kani::proof]
fn credit_metered_drop_retires_the_strong_word() {
    let ledger = crate::budget::MemoryBudget::new(4096);
    let owner = Rc::<u64, Budget<'_>>::try_new_in(kani::any(), Budget::Limited(&ledger))
        .ok()
        .unwrap();
    let bytes = ledger.occupied();
    let (strong, weak) = credit_live(&owner);
    let ptr = owner.ptr;
    drop(owner);
    if strong > 1 {
        assert!(words(ptr) == (strong - 1, weak) && ledger.occupied() == bytes);
    } else if weak > 1 {
        assert!(words(ptr) == (count::retired_state(bytes), weak - 1));
        assert!(ledger.occupied() == bytes);
        kani::cover!(true, "retired with the layout recorded");
        // The one remaining weak credit, as a handle, frees and refunds.
        set_words(ptr, count::retired_state(bytes), 1);
        drop(unsafe { crate::rc::Weak::<u64, Budget<'_>>::from_raw(Some(ptr)) });
        assert!(ledger.occupied() == 0);
    } else {
        assert!(ledger.occupied() == 0);
        kani::cover!(true, "retired, freed and refunded");
    }
}

// try_unwrap and into_inner consume the handle: the value only from the last
// strong credit; otherwise the handle is returned, or one credit is released.
#[kani::proof]
fn credit_unwrap_takes_only_the_last_strong_credit() {
    let value: u64 = kani::any();
    let owner = Rc::<u64>::try_new(value).ok().unwrap();
    let (strong, weak) = credit_live(&owner);
    let ptr = owner.ptr;
    if kani::any() {
        match Rc::try_unwrap(owner) {
            Ok(out) => {
                assert!(strong == 1 && out == value);
                assert!(weak == 1 || words(ptr) == (0, weak - 1));
                kani::cover!(weak > 1, "unwrapped, kept by a weak handle");
            }
            Err(returned) => {
                assert!(strong > 1 && words(ptr) == (strong, weak));
                core::mem::forget(returned);
            }
        }
    } else {
        match Rc::into_inner(owner) {
            Some(out) => {
                assert!(strong == 1 && out == value);
                assert!(weak == 1 || words(ptr) == (0, weak - 1));
            }
            None => {
                assert!(strong > 1 && words(ptr) == (strong - 1, weak));
                kani::cover!(true, "into_inner released one of several");
            }
        }
    }
}

// The raw entries: into_raw retires the handle and keeps its credit in the
// pointer; from_raw rebuilds it; the two count functions move one credit.
#[kani::proof]
fn credit_raw_pointer_keeps_the_credit() {
    let owner = Rc::<u64>::try_new(kani::any()).ok().unwrap();
    let (strong, weak) = credit_live(&owner);
    let raw = Rc::into_raw(owner);
    assert!(words(raw) == (strong, weak));
    match unsafe { Rc::<u64>::try_increment_strong_count(raw) } {
        Ok(()) => {
            assert!(strong < MAX_COUNT && words(raw) == (strong + 1, weak));
            unsafe { Rc::<u64>::decrement_strong_count(raw) };
            assert!(words(raw) == (strong, weak));
            kani::cover!(true, "one raw credit added and released");
        }
        Err(_) => assert!(strong == MAX_COUNT && words(raw) == (strong, weak)),
    }
    let owner = unsafe { Rc::<u64>::from_raw(raw) };
    assert!(words(owner.ptr) == (strong, weak));
    core::mem::forget(owner);
}

// Weak handles of a live block.
#[kani::proof]
fn credit_weak_of_a_live_block() {
    let owner = Rc::<u64>::try_new(kani::any()).ok().unwrap();
    let (held, strong, weak) = credit_live_weak(&owner);
    match held.try_upgrade() {
        Ok(Some(second)) => {
            assert!(strong < MAX_COUNT && words(owner.ptr) == (strong + 1, weak));
            core::mem::forget(second);
            set_words(owner.ptr, strong, weak);
            kani::cover!(true, "upgraded");
        }
        Ok(None) => assert!(false),
        Err(_) => assert!(strong == MAX_COUNT && words(owner.ptr) == (strong, weak)),
    }
    match held.try_clone() {
        Ok(second) => {
            assert!(weak < MAX_COUNT && words(owner.ptr) == (strong, weak + 1));
            drop(second);
            assert!(words(owner.ptr) == (strong, weak));
        }
        Err(_) => assert!(weak == MAX_COUNT && words(owner.ptr) == (strong, weak)),
    }
    let raw = held.into_raw();
    assert!(words(owner.ptr) == (strong, weak));
    let held = unsafe { RcWeak::<u64>::from_raw(raw) };
    drop(held);
    assert!(words(owner.ptr) == (strong, weak - 1));
    core::mem::forget(owner);
}

// Weak handles of a retired block, and the empty handle.
#[kani::proof]
fn credit_weak_of_a_retired_block() {
    let (held, ptr, weak) = credit_dead();
    assert!(matches!(held.try_upgrade(), Ok(None)) && words(ptr) == (0, weak));
    match held.try_clone() {
        Ok(second) => {
            assert!(weak < MAX_COUNT && words(ptr) == (0, weak + 1));
            drop(second);
            assert!(words(ptr) == (0, weak));
        }
        Err(_) => assert!(weak == MAX_COUNT && words(ptr) == (0, weak)),
    }
    drop(held);
    if weak > 1 {
        assert!(words(ptr) == (0, weak - 1));
        kani::cover!(true, "another weak handle keeps the header");
    } else {
        kani::cover!(true, "the last weak credit frees the block");
    }
    let empty = RcWeak::<u64>::new();
    assert!(matches!(empty.try_upgrade(), Ok(None)));
    let second = empty.try_clone().ok().unwrap();
    assert!(second.into_raw().is_none());
}

// The cyclic constructors: the construction weak is the only credit until the
// publication; a refusal releases it.
#[kani::proof]
#[kani::unwind(3)]
fn credit_cyclic_constructors_publish_one_strong_credit() {
    let keep: bool = kani::any();
    let accept: bool = kani::any();
    let kept = core::cell::Cell::new(None);
    let result = if kani::any() {
        Rc::<u64>::try_new_cyclic(|weak| {
            assert!(words(weak.ptr.unwrap()) == (0, 1));
            assert!(matches!(weak.try_upgrade(), Ok(None)));
            if keep {
                kept.set(weak.try_clone().ok());
            }
            if accept { Ok(7) } else { Err(()) }
        })
        .map_err(|_| ())
    } else {
        Rc::<u64>::try_init_cyclic_in(Unmetered, |weak, slot| {
            assert!(words(weak.ptr.unwrap()) == (0, 1));
            assert!(matches!(weak.try_upgrade(), Ok(None)));
            if keep {
                kept.set(weak.try_clone().ok());
            }
            if accept {
                slot.write(7).map_err(|_| ())
            } else {
                Err(())
            }
        })
        .map_err(|_| ())
    };
    let other: Option<RcWeak<u64>> = kept.take();
    match result {
        Ok(owner) => {
            assert!(accept && words(owner.ptr) == (1, 1 + other.is_some() as usize));
            kani::cover!(other.is_some(), "published with a second weak handle");
            drop(other);
            fresh(owner);
        }
        Err(()) => {
            assert!(!accept);
            if let Some(other) = other {
                assert!(words(other.ptr.unwrap()).1 == 1);
                assert!(matches!(other.try_upgrade(), Ok(None)));
                kani::cover!(true, "refused, the header kept by the second weak handle");
            }
        }
    }
}

// try_make_mut: unique, moved away from weak handles, or cloned away from
// other strong credits. The handle ends on a block of words (1, 1) or stays.
#[kani::proof]
#[kani::unwind(3)]
fn credit_make_mut_moves_exactly_one_strong_credit() {
    let value: u64 = kani::any();
    let mut owner = Rc::<u64>::try_new(value).ok().unwrap();
    let (strong, weak) = credit_live(&owner);
    let old = owner.ptr;
    let out = Rc::try_make_mut(&mut owner).ok().unwrap();
    assert!(*out == value);
    if strong == 1 && weak == 1 {
        assert!(owner.ptr == old && words(old) == (1, 1));
        drop(owner);
    } else if strong == 1 {
        assert!(owner.ptr != old && words(owner.ptr) == (1, 1) && words(old) == (0, weak - 1));
        kani::cover!(true, "moved away from the weak handles");
        drop(owner);
    } else {
        assert!(owner.ptr != old && words(owner.ptr) == (1, 1) && words(old) == (strong - 1, weak));
        kani::cover!(true, "cloned away from the other strong credits");
        drop(owner);
    }
}

// The macros that expand at user sites, and downcast: the handle is moved
// through a raw pointer and the words do not change.
#[kani::proof]
fn credit_unsizing_and_downcast_keep_the_credit() {
    let owner = Rc::<u64>::try_new(kani::any()).ok().unwrap();
    let (held, strong, weak) = credit_live_weak(&owner);
    let ptr = owner.ptr;
    let any: Rc<dyn core::any::Any> = crate::rc_unsize!(owner => dyn core::any::Any);
    assert!(words(ptr) == (strong, weak));
    let any_weak: RcWeak<dyn core::any::Any> = crate::rc_weak_unsize!(held => dyn core::any::Any);
    assert!(words(ptr) == (strong, weak));
    let refused = Rc::<dyn core::any::Any>::downcast::<u8>(any).err().unwrap();
    assert!(words(ptr) == (strong, weak));
    let back = Rc::<dyn core::any::Any>::downcast::<u64>(refused)
        .ok()
        .unwrap();
    assert!(back.ptr == ptr && words(ptr) == (strong, weak));
    let pinned = unsafe { Rc::into_pin_unchecked(back) };
    let pinned = crate::pin_rc_unsize!(pinned => dyn core::any::Any);
    assert!(words(ptr) == (strong, weak));
    core::mem::forget(pinned);
    drop(any_weak);
    assert!(words(ptr) == (strong, weak - 1));
    kani::cover!(true, "unsized, downcast and repinned");
}
