//! Closure harnesses of the ScratchBuf wrapper (issue #16, unit 8;
//! docs/premise-proofs.md).
//!
//! ScratchBuf has one word, `values: Vec<T, P, L>`; its invariant is the Vec
//! invariant of that field (scripts/owner_closure.py, `WRAPPERS`). The field is
//! private to `scratch::owned`, so these harnesses reach it only through the
//! public constructors and getters. Each harness runs the actual constructors
//! at a zero-sized element and asserts the Vec invariant of the field, read
//! through the public getters, and the rule B pairing of its pointer.
use crate::budget::{AllocationPolicy, Budget, Unmetered};
use crate::scratch::ScratchBuf;
use crate::vec::{LengthLimit, LengthPolicy, Unlimited, Vec};
use crate::{TryClone, TryCloneIn};
use core::{mem, ptr::NonNull};

/// An arbitrary Vec of zero-sized elements under the Vec invariant
/// `len <= cap <= limit`, read through the reviewed one-expression getters.
fn closure_vec_owner<P: AllocationPolicy, L: LengthPolicy>(policy: P, limit: L) -> Vec<(), P, L> {
    // SAFETY: zero-sized elements need no storage; the words are restricted below.
    let owner = unsafe {
        Vec::from_raw_parts(NonNull::dangling(), kani::any(), kani::any(), policy, limit)
    };
    kani::assume(owner.len() <= owner.capacity() && owner.capacity() <= owner.max_len());
    owner
}

/// The exit check: the Vec invariant of the field and its zero-sized pairing.
fn closure_valid<P: AllocationPolicy, L: LengthPolicy>(owner: &ScratchBuf<(), P, L>) -> bool {
    owner.len() <= owner.capacity()
        && owner.capacity() <= owner.max_len()
        && owner.as_slice().as_ptr().addr() == mem::align_of::<()>()
}

/// The six struct literals of ScratchBuf: `new` (also `Default`, `TryDefault`),
/// `try_with_capacity_in` (also `try_with_capacity`),
/// `try_with_capacity_and_limit_in` (also `try_with_capacity_and_limit`),
/// `from_vec`, `try_clone` and `try_clone_in`.
#[kani::proof]
fn closure_constructors_establish_the_invariant() {
    let owner = ScratchBuf::<()>::new();
    assert!(closure_valid(&owner) && owner.is_empty());
    let owner = <ScratchBuf<()> as Default>::default();
    assert!(closure_valid(&owner) && owner.is_empty());
    let owner = <ScratchBuf<()> as crate::TryDefault>::try_default();
    assert!(matches!(owner, Ok(ref s) if closure_valid(s) && s.is_empty()));
    let requested: usize = kani::any();
    let limit: usize = kani::any();
    if let Ok(owner) = ScratchBuf::<()>::try_with_capacity(requested) {
        assert!(closure_valid(&owner) && owner.is_empty() && owner.capacity() >= requested);
    }
    let owner = ScratchBuf::<(), _>::try_with_capacity_in(requested, Unmetered);
    assert!(
        matches!(owner, Ok(ref s) if closure_valid(s) && s.is_empty() && s.capacity() >= requested)
    );
    let owner = ScratchBuf::<()>::try_with_capacity_and_limit(requested, limit);
    if let Ok(ref s) = owner {
        assert!(
            closure_valid(s) && s.is_empty() && s.capacity() >= requested && s.max_len() == limit
        );
    }
    kani::cover!(owner.is_ok());
    kani::cover!(owner.is_err());
    let owner = ScratchBuf::<(), _>::try_with_capacity_and_limit_in(requested, limit, Unmetered);
    if let Ok(ref s) = owner {
        assert!(
            closure_valid(s) && s.is_empty() && s.capacity() >= requested && s.max_len() == limit
        );
    }
}

fn closure_copies_case<L: LengthPolicy>(limit: L) {
    let source = ScratchBuf::from_vec(closure_vec_owner(Unmetered, limit));
    assert!(closure_valid(&source));
    let (len, cap, max) = (source.len(), source.capacity(), source.max_len());
    // try_clone: a copy of the same length, capacity at least the source's.
    let copy = source.try_clone();
    if let Ok(ref copy) = copy {
        assert!(
            closure_valid(copy)
                && copy.len() == len
                && copy.capacity() >= cap
                && copy.max_len() == max
        );
    }
    kani::cover!(copy.is_ok() && len > 0);
    // try_clone_in: the same under a budget handle.
    let copy = source.try_clone_in(Budget::Unmetered);
    if let Ok(ref copy) = copy {
        assert!(
            copy.len() == len && copy.len() <= copy.capacity() && copy.capacity() <= copy.max_len()
        );
        assert!(copy.capacity() >= cap && copy.as_slice().as_ptr().addr() == mem::align_of::<()>());
    }
    kani::cover!(copy.is_ok() && len > 0);
    assert!(closure_valid(&source) && source.len() == len);
    // into_vec hands back the field: the Vec invariant of the returned value.
    let values = source.into_vec();
    assert!(
        values.len() == len
            && values.len() <= values.capacity()
            && values.capacity() <= values.max_len()
    );
}

/// `from_vec` of every Vec under its invariant, and the two copies of such a
/// ScratchBuf, under `LengthLimit` (any word) and `Unlimited`.
#[kani::proof]
fn closure_from_vec_and_copies_establish_the_invariant() {
    closure_copies_case(LengthLimit::new(kani::any()));
    closure_copies_case(Unlimited);
}
