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

/// The borrowed Scratch owner (issue #16, unit 8): its two words are
/// `storage` and `len`, its invariant `len <= storage.len()`.
mod borrowed {
    use crate::Checked;
    use crate::scratch::Scratch;
    use core::{mem::MaybeUninit, ptr::NonNull, slice};

    /// The Scratch invariant in the owner's own words.
    fn closure_invariant<T>(owner: &Scratch<'_, T>) -> bool {
        owner.len.get() <= owner.storage.len()
    }

    /// A storage of `cap` zero-sized cells.
    fn closure_cells(cap: usize) -> &'static mut [MaybeUninit<()>] {
        // SAFETY: zero-sized cells occupy no bytes; a dangling aligned pointer is a
        // valid slice of any length for them.
        unsafe { slice::from_raw_parts_mut(NonNull::<MaybeUninit<()>>::dangling().as_ptr(), cap) }
    }

    /// An arbitrary Scratch of zero-sized elements under its invariant.
    fn closure_scratch() -> Scratch<'static, ()> {
        let owner = Scratch {
            storage: closure_cells(kani::any()),
            len: Checked::new(kani::any()),
        };
        kani::assume(closure_invariant(&owner));
        owner
    }

    /// The exit check: the invariant, and the storage the owner started with.
    fn closure_exit<T>(owner: &Scratch<'_, T>, cap: usize, base: *const MaybeUninit<T>) {
        assert!(closure_invariant(owner));
        assert!(owner.capacity() == cap && owner.storage.as_ptr() == base);
    }

    /// The struct literal of `Scratch::new`, for a storage of every length.
    #[kani::proof]
    fn closure_constructor_establishes_the_invariant() {
        let cap: usize = kani::any();
        let owner = Scratch::new(closure_cells(cap));
        assert!(closure_invariant(&owner) && owner.is_empty() && owner.capacity() == cap);
    }

    /// `try_push`: the length grows by one, or the owner and the value are kept.
    #[kani::proof]
    fn closure_push_preserves_the_invariant() {
        let mut owner = closure_scratch();
        let (len, cap, base) = (owner.len(), owner.capacity(), owner.storage.as_ptr());
        let pushed = owner.try_push(()).is_ok();
        closure_exit(&owner, cap, base);
        assert!(owner.len() == if pushed { len + 1 } else { len });
        assert!(pushed == (len < cap));
        kani::cover!(pushed && len > 0);
        kani::cover!(!pushed);
    }

    /// `pop`: one fewer, or `None` on an empty owner.
    #[kani::proof]
    fn closure_pop_preserves_the_invariant() {
        let mut owner = closure_scratch();
        let (len, cap, base) = (owner.len(), owner.capacity(), owner.storage.as_ptr());
        let popped = owner.pop().is_some();
        closure_exit(&owner, cap, base);
        assert!(popped == (len > 0));
        assert!(owner.len() == if popped { len - 1 } else { 0 });
        kani::cover!(popped && len > 1);
    }

    /// `truncate` to any length, and `clear`.
    #[kani::proof]
    fn closure_truncate_preserves_the_invariant() {
        let mut owner = closure_scratch();
        let (len, cap, base) = (owner.len(), owner.capacity(), owner.storage.as_ptr());
        let keep: usize = kani::any();
        owner.truncate(keep);
        closure_exit(&owner, cap, base);
        assert!(owner.len() == len.min(keep));
        kani::cover!(keep < len);
        owner.clear();
        closure_exit(&owner, cap, base);
        assert!(owner.is_empty());
    }

    /// `try_extend_copy` and the copy path of `try_extend_cloned`, both through
    /// `copy_admitted`, for a source of every length.
    #[kani::proof]
    fn closure_extend_copy_preserves_the_invariant() {
        let mut owner = closure_scratch();
        let (len, cap, base) = (owner.len(), owner.capacity(), owner.storage.as_ptr());
        let source = closure_cells(kani::any());
        // SAFETY: a slice of initialized zero-sized values over the same dangling address.
        let source: &[()] = unsafe { slice::from_raw_parts(source.as_ptr().cast(), source.len()) };
        let count = source.len();
        let admitted = len.checked_add(count).is_some_and(|end| end <= cap);
        let result = if kani::any() {
            owner.try_extend_copy(source)
        } else {
            owner.try_extend_cloned(source)
        };
        closure_exit(&owner, cap, base);
        assert!(result.is_ok() == admitted);
        assert!(owner.len() == if admitted { len + count } else { len });
        kani::cover!(admitted && count > 0);
        kani::cover!(!admitted);
    }

    /// `try_resize` at `()`: the zero-sized copy path publishes the admitted
    /// length; a shorter request truncates.
    #[kani::proof]
    fn closure_resize_preserves_the_invariant() {
        let mut owner = closure_scratch();
        let (len, cap, base) = (owner.len(), owner.capacity(), owner.storage.as_ptr());
        let new_len: usize = kani::any();
        let result = owner.try_resize(new_len, &());
        closure_exit(&owner, cap, base);
        assert!(result.is_ok() == (new_len <= len || new_len <= cap));
        assert!(owner.len() == if result.is_ok() { new_len } else { len });
        kani::cover!(result.is_ok() && new_len > len);
        kani::cover!(result.is_err());
    }
}
