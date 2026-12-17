//! Original storage-growth publication, with unrestricted numeric unit storage.
use super::*;

fn publication<L: LengthPolicy>(
    len: usize,
    capacity: usize,
    needed: usize,
    policy: L,
    exact: bool,
) {
    let mut owner = super::query_proofs::numeric_unit_owner(len, capacity, policy);
    let pointer = owner.as_slice().as_ptr();
    let limit = owner.max_len();
    let expected = geometry::growth_for_layout(capacity, needed, limit, 0, exact).unwrap();
    assert!(owner.grow_to(needed, exact) == Ok(()));
    assert!(owner.len() == len && owner.capacity() == expected && owner.max_len() == limit);
    assert!(needed <= owner.capacity() && owner.capacity() <= limit);
    assert!(owner.as_slice().as_ptr() == pointer && owner.layout().size() == 0);
}

#[kani::proof]
fn storage_growth_publishes_only_the_admitted_capacity_for_every_numeric_owner() {
    let len: usize = kani::any();
    let capacity: usize = kani::any();
    let needed: usize = kani::any();
    let limit: usize = kani::any();
    let exact: bool = kani::any();
    kani::assume(len <= capacity && capacity < needed && needed <= limit);
    publication(len, capacity, needed, LengthLimit::new(limit), exact);
    publication(len, capacity, needed, Unlimited, exact);
}

/// A full owner's push grows exactly as `grow(1, false)` proposes, or refuses
/// with the same error and leaves length and capacity unchanged.
fn push_growth<L: LengthPolicy>(len: usize, policy: L) {
    let mut owner = super::query_proofs::numeric_unit_owner(len, len, policy);
    let limit = owner.max_len();
    let expected = required_len(len, 1, limit)
        .and_then(|needed| geometry::growth_for_layout(len, needed, limit, 0, false));
    match owner.try_push(()) {
        Ok(()) => {
            assert!(Ok(owner.capacity()) == expected);
            assert!(owner.len() == len + 1 && owner.capacity() <= limit);
        }
        Err(rejected) => {
            assert!(expected.err() == Some(rejected.error));
            assert!(owner.len() == len && owner.capacity() == len);
        }
    }
}

#[kani::proof]
fn push_growth_matches_grow_one_for_every_full_numeric_owner() {
    let len: usize = kani::any();
    let limit: usize = kani::any();
    kani::assume(len <= limit);
    push_growth(len, LengthLimit::new(limit));
    push_growth(len, Unlimited);
}

// Closure harnesses (issue #16, unit 1 step 5): the capacity writes of
// `resize_storage` and `grow_for_push`, driven through every unconditional
// entry point from an arbitrary owner that satisfies only `closure_invariant`.
use super::query_proofs::{closure_exit, closure_owner};

fn closure_reserve_case<L: LengthPolicy>(limit: L, exact: bool) {
    let mut owner = closure_owner::<(), _, _>(Unmetered, limit);
    let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
    let additional: usize = kani::any();
    let result = if exact {
        owner.try_reserve_exact(additional)
    } else {
        owner.try_reserve(additional)
    };
    closure_exit(&owner, max);
    assert!(owner.len() == len);
    match result {
        Ok(()) => assert!(cap <= owner.capacity() && owner.capacity() - len >= additional),
        Err(_) => assert!(owner.capacity() == cap),
    }
}
#[kani::proof]
fn closure_reserve_preserves_the_invariant() {
    closure_reserve_case(LengthLimit::new(kani::any()), false);
    closure_reserve_case(Unlimited, false);
}
#[kani::proof]
fn closure_reserve_exact_preserves_the_invariant() {
    closure_reserve_case(LengthLimit::new(kani::any()), true);
    closure_reserve_case(Unlimited, true);
}

fn closure_grow_case<L: LengthPolicy>(limit: L) {
    let mut owner = closure_owner::<(), _, _>(Unmetered, limit);
    let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
    let additional: usize = kani::any();
    let result = owner.grow(additional, kani::any());
    closure_exit(&owner, max);
    assert!(owner.len() == len);
    match result {
        Ok(()) => assert!(owner.capacity() - len >= additional),
        Err(_) => assert!(owner.capacity() == cap),
    }
}
#[kani::proof]
fn closure_grow_preserves_the_invariant() {
    closure_grow_case(LengthLimit::new(kani::any()));
    closure_grow_case(Unlimited);
}

fn closure_reserve_length_case<L: LengthPolicy>(limit: L) {
    let mut owner = closure_owner::<(), _, _>(Unmetered, limit);
    let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
    let additional: usize = kani::any();
    let result = owner.reserve_length(additional);
    closure_exit(&owner, max);
    assert!(owner.len() == len);
    match result {
        // The value the bulk writers publish as the new length.
        Ok(needed) => {
            assert!(len.checked_add(additional) == Some(needed) && needed <= owner.capacity())
        }
        Err(_) => assert!(owner.capacity() == cap),
    }
}
#[kani::proof]
fn closure_reserve_length_preserves_the_invariant() {
    closure_reserve_length_case(LengthLimit::new(kani::any()));
    closure_reserve_length_case(Unlimited);
}

fn closure_push_case<L: LengthPolicy>(limit: L) {
    let mut owner = closure_owner::<(), _, _>(Unmetered, limit);
    let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
    let result = owner.try_push(());
    closure_exit(&owner, max);
    match result {
        Ok(()) => assert!(owner.len() == len + 1 && cap <= owner.capacity()),
        Err(_) => assert!(owner.len() == len && owner.capacity() == cap),
    }
}
#[kani::proof]
fn closure_push_preserves_the_invariant() {
    closure_push_case(LengthLimit::new(kani::any()));
    closure_push_case(Unlimited);
}

fn closure_shrink_case<L: LengthPolicy>(limit: L) {
    let mut owner = closure_owner::<(), _, _>(Unmetered, limit);
    let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
    // A zero-sized element returns before the capacity write; the sized
    // instantiations are in the stubbed harnesses.
    assert!(owner.try_shrink_to(kani::any()) == Ok(()));
    assert!(owner.try_shrink_to_fit() == Ok(()));
    closure_exit(&owner, max);
    assert!(owner.len() == len && owner.capacity() == cap);
}
#[kani::proof]
fn closure_shrink_preserves_the_invariant_of_a_unit_owner() {
    closure_shrink_case(LengthLimit::new(kani::any()));
    closure_shrink_case(Unlimited);
}

// Issue #16, group A (owner decision of 2026-12-17): `Capacity<T>` closed as an
// owner in the instantiated-kani form, at `T = ()` and the sized pointer-free
// instantiations. Its one word is the count; its invariant is the byte bound of
// the array layout. The `for_slice` literal is the one `core-semantics` site
// (scripts/owner_closure.py); the call in `Vec::from_raw_parts` is the public
// unsafe caller's promise; every other site runs here.
pub(super) mod capacity_closure {
    use super::*;
    use crate::capacity::Capacity;

    /// The invariant of a `Capacity<T>`: its count has a valid array layout for `T`.
    pub(in super::super) fn closure_invariant<T>(owner: &Capacity<T>) -> bool {
        crate::layout::array::<T>(owner.get()).is_ok()
    }
    /// An arbitrary `Capacity<T>` under `closure_invariant`, and nothing else.
    pub(in super::super) fn closure_capacity<T>() -> Capacity<T> {
        // SAFETY: only the counts the assumption admits are kept.
        let owner = unsafe { Capacity::<T>::from_validated_raw(kani::any()) };
        kani::assume(closure_invariant(&owner));
        owner
    }

    #[repr(align(64))]
    struct Wide([u8; 64]);

    fn constructors_case<T>() {
        let empty = Capacity::<T>::empty(kani::any());
        assert!(closure_invariant(&empty));
        if let Ok((capacity, layout)) = Capacity::<T>::try_new(kani::any()) {
            assert!(closure_invariant(&capacity));
            assert!(capacity.layout() == layout);
        }
        // The literal of the unsafe constructor, given the count of a Capacity<T>.
        let source = closure_capacity::<T>();
        // SAFETY: the count of a Capacity<T> has a valid array layout for T.
        let copy = unsafe { Capacity::<T>::from_validated_raw(source.get()) };
        assert!(closure_invariant(&copy) && copy.get() == source.get());
        kani::cover!(source.get() > 1);
    }
    #[kani::proof]
    fn closure_capacity_constructors_establish_the_invariant() {
        constructors_case::<()>();
        constructors_case::<u8>();
        constructors_case::<u64>();
        constructors_case::<[u64; 200]>();
        constructors_case::<Wide>();
    }
}

// Second instantiation (issue #16, unit 1 step 6): the same capacity paths at
// sized elements. No storage exists: `-Z stubbing` replaces the three storage
// functions, so the owner's words range over every admitted value and the
// allocator succeeds or refuses on every call. The module compiles only with
// `--cfg jzap_closure_stubs` (a stub attribute needs `-Z stubbing`).
#[cfg(jzap_closure_stubs)]
mod sized {
    use super::super::query_proofs::{closure_exit, closure_invariant};
    use super::*;

    /// The byte bound of the capacity word: `cap * size <= isize::MAX`. It is
    /// the invariant of the closed `Capacity` type.
    fn closure_byte_bound<T, P: AllocationPolicy, L: LengthPolicy>(owner: &Vec<T, P, L>) -> bool {
        crate::layout::array::<T>(owner.cap.get()).is_ok()
    }

    /// An arbitrary owner of sized elements for the pointer-free capacity
    /// paths: every length and every capacity that `Capacity::try_new` admits,
    /// under `closure_invariant`, and nothing else. The pointer names no
    /// storage; the storage functions are replaced and no element is read or
    /// written.
    fn closure_sized_owner<T, L: LengthPolicy>(limit: L) -> Vec<T, Unmetered, L> {
        assert!(mem::size_of::<T>() != 0);
        let Ok((cap, _)) = crate::capacity::Capacity::<T>::try_new(kani::any()) else {
            kani::assume(false);
            unreachable!()
        };
        // Rule B: a nonempty owner holds the one allocation of its layout, a
        // fresh address recorded in LIVE; an empty owner holds the dangling pointer.
        let ptr = match crate::layout::array::<T>(cap.get()) {
            Ok(layout) if layout.size() != 0 => {
                let p = fresh(layout);
                unsafe { LIVE = Some((p.as_ptr().addr(), layout)) };
                p.cast()
            }
            _ => {
                unsafe { LIVE = None };
                NonNull::dangling()
            }
        };
        let owner = Vec {
            ptr,
            len: Checked::new(kani::any()),
            cap,
            policy: Unmetered,
            limit,
            marker: PhantomData,
        };
        kani::assume(closure_invariant(&owner));
        owner
    }

    // Rule B (issue #16, unit 7): the single allocation the fixture owner
    // holds, as (address, layout). The stubs below allocate fresh distinct
    // aligned addresses, require the owner's recorded allocation on every
    // reallocation and deallocation, and record what they return.
    static mut LIVE: Option<(usize, Layout)> = None;
    static mut NEXT: usize = 2;
    fn fresh(layout: Layout) -> NonNull<u8> {
        let index = unsafe { NEXT };
        unsafe { NEXT = index + 1 };
        NonNull::without_provenance(core::num::NonZeroUsize::new(layout.align() * index).unwrap())
    }
    /// The pairing of rule B: the pointer is the recorded allocation of
    /// `layout::array::<T>(cap)`, or dangling when that layout is empty.
    fn paired<T, L: LengthPolicy>(owner: &Vec<T, Unmetered, L>) -> bool {
        match crate::layout::array::<T>(owner.capacity()) {
            Ok(layout) if layout.size() != 0 => {
                (unsafe { LIVE }) == Some((owner.as_ptr().addr(), layout))
            }
            Ok(_) => owner.as_ptr().addr() == mem::align_of::<T>(),
            Err(_) => false,
        }
    }

    fn refusal(layout: Layout) -> Error {
        Error::Allocation {
            size: layout.size(),
            align: layout.align(),
        }
    }
    /// Stands in for `storage::allocate`: the dangling address of an empty
    /// layout, else a fresh recorded allocation or a refusal.
    fn allocate(layout: Layout, _budget: Accounting<'_>) -> Result<NonNull<u8>, Error> {
        if layout.size() == 0 {
            return Ok(NonNull::without_provenance(
                core::num::NonZeroUsize::new(layout.align()).unwrap(),
            ));
        }
        if kani::any() {
            let p = fresh(layout);
            unsafe { LIVE = Some((p.as_ptr().addr(), layout)) };
            Ok(p)
        } else {
            Err(refusal(layout))
        }
    }
    /// Stands in for `storage::reallocate`: requires the recorded allocation
    /// of `old`; returns the same or a fresh recorded allocation of `new` (the
    /// dangling address of an empty `new`), or a refusal that keeps `old`.
    unsafe fn reallocate(
        ptr: NonNull<u8>,
        old: Layout,
        new: Layout,
        _budget: Accounting<'_>,
    ) -> Result<NonNull<u8>, Error> {
        if old.size() != 0 {
            assert!(unsafe { LIVE } == Some((ptr.as_ptr().addr(), old)));
        }
        if !kani::any::<bool>() {
            return Err(refusal(new));
        }
        if new.size() == 0 {
            unsafe { LIVE = None };
            return Ok(NonNull::without_provenance(
                core::num::NonZeroUsize::new(new.align()).unwrap(),
            ));
        }
        let p = if old.size() != 0 && kani::any() {
            ptr
        } else {
            fresh(new)
        };
        unsafe { LIVE = Some((p.as_ptr().addr(), new)) };
        Ok(p)
    }
    /// Stands in for `storage::deallocate`: requires the recorded allocation.
    unsafe fn deallocate(ptr: NonNull<u8>, layout: Layout, _budget: Accounting<'_>) {
        if layout.size() != 0 {
            assert!(unsafe { LIVE } == Some((ptr.as_ptr().addr(), layout)));
            unsafe { LIVE = None };
        }
    }

    fn exit<T, L: LengthPolicy>(owner: &Vec<T, Unmetered, L>, limit: usize) {
        closure_exit(owner, limit);
        assert!(closure_byte_bound(owner));
        assert!(paired(owner));
    }

    fn reserve<T, L: LengthPolicy>(limit: L, exact: bool) {
        let mut owner = closure_sized_owner::<T, _>(limit);
        let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
        let additional: usize = kani::any();
        let result = if exact {
            owner.try_reserve_exact(additional)
        } else {
            owner.try_reserve(additional)
        };
        exit(&owner, max);
        assert!(owner.len() == len);
        match result {
            Ok(()) => assert!(cap <= owner.capacity() && owner.capacity() - len >= additional),
            Err(_) => assert!(owner.capacity() == cap),
        }
        kani::cover!(result.is_ok() && owner.capacity() > cap);
        kani::cover!(matches!(result, Err(Error::Allocation { .. })));
        kani::cover!(matches!(result, Err(Error::Layout)));
    }
    fn grow<T, L: LengthPolicy>(limit: L) {
        let mut owner = closure_sized_owner::<T, _>(limit);
        let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
        let additional: usize = kani::any();
        let result = owner.grow(additional, kani::any());
        exit(&owner, max);
        assert!(owner.len() == len);
        match result {
            Ok(()) => assert!(owner.capacity() - len >= additional),
            Err(_) => assert!(owner.capacity() == cap),
        }
    }
    fn reserve_length<T, L: LengthPolicy>(limit: L) {
        let mut owner = closure_sized_owner::<T, _>(limit);
        let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
        let additional: usize = kani::any();
        let result = owner.reserve_length(additional);
        exit(&owner, max);
        assert!(owner.len() == len);
        match result {
            Ok(needed) => {
                assert!(len.checked_add(additional) == Some(needed) && needed <= owner.capacity())
            }
            Err(_) => assert!(owner.capacity() == cap),
        }
    }
    fn shrink<T, L: LengthPolicy>(limit: L) {
        let mut owner = closure_sized_owner::<T, _>(limit);
        let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
        let minimum: usize = kani::any();
        let result = if kani::any() {
            owner.try_shrink_to(minimum)
        } else {
            owner.try_shrink_to_fit()
        };
        exit(&owner, max);
        assert!(owner.len() == len && owner.capacity() <= cap);
        if result.is_err() {
            assert!(owner.capacity() == cap);
        }
        kani::cover!(result.is_ok() && owner.capacity() < cap);
        kani::cover!(result.is_err());
    }
    /// The storage transition of a full owner's push, on the words `try_push`
    /// passes and stores back. The element write that follows needs storage
    /// and is not run here.
    fn push_growth<T, L: LengthPolicy>(limit: L) {
        let mut owner = closure_sized_owner::<T, _>(limit);
        let (len, cap, max) = (owner.len(), owner.capacity(), owner.max_len());
        if len >= cap {
            let (mut ptr, mut words) = (owner.ptr, owner.cap);
            // SAFETY: the storage functions are replaced; no storage is touched.
            let result = unsafe {
                grow_for_push(
                    &mut ptr,
                    &mut words,
                    len,
                    max,
                    crate::budget::Accounting::Unmetered,
                )
            };
            match result {
                Ok(()) => {
                    owner.ptr = ptr;
                    owner.cap = words;
                    assert!(len < owner.capacity());
                }
                Err(_) => assert!(words.get() == cap && ptr == owner.ptr),
            }
        }
        exit(&owner, max);
        assert!(owner.len() == len);
    }
    fn constructors<T>() {
        let capacity: usize = kani::any();
        let limit: usize = kani::any();
        match Vec::<T>::try_with_capacity_in(capacity, Unmetered) {
            Ok(owner) => {
                assert!(owner.len() == 0 && owner.capacity() >= capacity);
                exit(&owner, usize::MAX);
            }
            Err(error) => assert!(matches!(error, Error::Layout | Error::Allocation { .. })),
        }
        match Vec::<T>::try_with_capacity_and_limit_in(capacity, limit, Unmetered) {
            Ok(owner) => {
                assert!(owner.len() == 0 && owner.capacity() >= capacity);
                exit(&owner, limit);
            }
            Err(_) => {}
        }
    }

    #[repr(align(64))]
    struct Aligned([u8; 64]);
    impl kani::Arbitrary for Aligned {
        fn any() -> Self {
            Aligned(kani::any())
        }
    }
    macro_rules! every_type {
        ($case:ident $(, $argument:expr)*) => {{
            $case::<u8, _>(LengthLimit::new(kani::any()) $(, $argument)*);
            $case::<u8, _>(Unlimited $(, $argument)*);
            $case::<u64, _>(LengthLimit::new(kani::any()) $(, $argument)*);
            $case::<u64, _>(Unlimited $(, $argument)*);
            $case::<[u64; 200], _>(LengthLimit::new(kani::any()) $(, $argument)*);
            $case::<[u64; 200], _>(Unlimited $(, $argument)*);
            $case::<Aligned, _>(LengthLimit::new(kani::any()) $(, $argument)*);
            $case::<Aligned, _>(Unlimited $(, $argument)*);
        }};
    }

    #[kani::proof]
    #[kani::stub(crate::storage::allocate, allocate)]
    #[kani::stub(crate::storage::reallocate, reallocate)]
    #[kani::stub(crate::storage::deallocate, deallocate)]
    fn closure_reserve_preserves_the_invariant_of_every_sized_owner() {
        every_type!(reserve, false);
    }
    #[kani::proof]
    #[kani::stub(crate::storage::allocate, allocate)]
    #[kani::stub(crate::storage::reallocate, reallocate)]
    #[kani::stub(crate::storage::deallocate, deallocate)]
    fn closure_reserve_exact_preserves_the_invariant_of_every_sized_owner() {
        every_type!(reserve, true);
    }
    #[kani::proof]
    #[kani::stub(crate::storage::allocate, allocate)]
    #[kani::stub(crate::storage::reallocate, reallocate)]
    #[kani::stub(crate::storage::deallocate, deallocate)]
    fn closure_grow_preserves_the_invariant_of_every_sized_owner() {
        every_type!(grow);
    }
    #[kani::proof]
    #[kani::stub(crate::storage::allocate, allocate)]
    #[kani::stub(crate::storage::reallocate, reallocate)]
    #[kani::stub(crate::storage::deallocate, deallocate)]
    fn closure_reserve_length_preserves_the_invariant_of_every_sized_owner() {
        every_type!(reserve_length);
    }
    #[kani::proof]
    #[kani::stub(crate::storage::allocate, allocate)]
    #[kani::stub(crate::storage::reallocate, reallocate)]
    #[kani::stub(crate::storage::deallocate, deallocate)]
    fn closure_shrink_preserves_the_invariant_of_every_sized_owner() {
        every_type!(shrink);
    }
    #[kani::proof]
    #[kani::stub(crate::storage::allocate, allocate)]
    #[kani::stub(crate::storage::reallocate, reallocate)]
    #[kani::stub(crate::storage::deallocate, deallocate)]
    fn closure_push_growth_preserves_the_invariant_of_every_sized_owner() {
        every_type!(push_growth);
    }
    #[kani::proof]
    #[kani::stub(crate::storage::allocate, allocate)]
    #[kani::stub(crate::storage::reallocate, reallocate)]
    #[kani::stub(crate::storage::deallocate, deallocate)]
    fn closure_capacity_constructors_establish_the_invariant_of_every_sized_owner() {
        constructors::<u8>();
        constructors::<u64>();
        constructors::<[u64; 200]>();
        constructors::<Aligned>();
    }

    // Issue #16, group A (owner decision of 2026-12-17): the call of the unsafe
    // Capacity constructor in `VecDeque::from_vec` re-wraps the count of the
    // consumed Vec. The words move without a dereference; the result is forgotten.
    fn capacity_from_vec_case<T, L: LengthPolicy>(owner: Vec<T, Unmetered, L>) {
        let cap = owner.capacity();
        let deque = crate::deque::VecDeque::from_vec(owner);
        assert!(deque.capacity() == cap);
        assert!(crate::layout::array::<T>(deque.capacity()).is_ok());
        core::mem::forget(deque);
    }
    fn capacity_from_vec_sized<T, L: LengthPolicy>(limit: L) {
        capacity_from_vec_case(closure_sized_owner::<T, _>(limit));
    }
    #[kani::proof]
    #[kani::stub(crate::storage::deallocate, deallocate)]
    fn closure_capacity_from_vec_establishes_the_invariant() {
        every_type!(capacity_from_vec_sized);
        capacity_from_vec_case(super::super::query_proofs::closure_owner::<(), _, _>(
            Unmetered,
            LengthLimit::new(kani::any()),
        ));
    }

    // Rule A (issue #16, Vec and Box local premises; approved by the owner on
    // 2026-11-28): the local facts of `resized_owner` and `push_growth_caller`
    // at the call of the product callee, each by a precondition stub of that
    // callee. A stub refuses after its assertion, so no storage is touched.
    mod local {
        use super::super::super::query_proofs::closure_owner;
        use super::*;

        /// `resized_owner`, local facts `s.len<=capacity<=s.limit` and
        /// `byte_valid(capacity,size)`: the capacity handed to resize_storage.
        fn resize_storage_precondition<T, P: AllocationPolicy, L: LengthPolicy>(
            owner: &mut Vec<T, P, L>,
            cap: usize,
        ) -> Result<(), Error> {
            assert!(owner.len.get() <= cap && cap <= owner.limit.max_len());
            assert!(crate::layout::array::<T>(cap).is_ok());
            Err(Error::Capacity)
        }
        /// `push_growth_caller`, local facts `len<=cap<=limit` and
        /// `byte_valid(cap,size)`: the words handed to grow_for_push.
        unsafe fn grow_for_push_precondition<T>(
            _ptr: &mut NonNull<T>,
            cap: &mut crate::capacity::Capacity<T>,
            len: usize,
            max_len: usize,
            _budget: Accounting<'_>,
        ) -> Result<(), Error> {
            assert!(len <= cap.get() && cap.get() <= max_len);
            assert!(crate::layout::array::<T>(cap.get()).is_ok());
            Err(Error::Capacity)
        }

        fn resize_run<T, L: LengthPolicy>(mut owner: Vec<T, Unmetered, L>) {
            let cap = owner.capacity();
            let result = match kani::any::<u8>() {
                0 => owner.grow(kani::any(), kani::any()),
                1 => owner.reserve_length(kani::any()).map(|_| ()),
                2 => owner.try_reserve(kani::any()),
                3 => owner.try_reserve_exact(kani::any()),
                _ => owner.try_shrink_to(kani::any()),
            };
            // The stub refuses with this error, and only the stub does so below the limit.
            kani::cover!(result == Err(Error::Capacity) && owner.capacity() == cap);
        }
        fn resize_case<T, L: LengthPolicy>(limit: L) {
            resize_run(closure_sized_owner::<T, _>(limit));
        }
        #[kani::proof]
        #[kani::stub(crate::vec::Vec::resize_storage, resize_storage_precondition)]
        #[kani::stub(crate::storage::deallocate, deallocate)]
        fn closure_resize_callers_establish_the_local_facts() {
            every_type!(resize_case);
            resize_run(closure_owner::<(), _, _>(
                Unmetered,
                LengthLimit::new(kani::any()),
            ));
            resize_run(closure_owner::<(), _, _>(Unmetered, Unlimited));
        }

        fn push_run<T, L: LengthPolicy>(mut owner: Vec<T, Unmetered, L>, value: T, full: bool) {
            // A sized fixture owns no storage: only the growth path runs, which is
            // every execution that reaches the callee.
            if full || owner.len() >= owner.capacity() {
                let result = owner.try_push(value);
                kani::cover!(result.is_err());
                core::mem::forget(result);
            }
        }
        fn push_case<T: kani::Arbitrary, L: LengthPolicy>(limit: L) {
            push_run(closure_sized_owner::<T, _>(limit), kani::any(), false);
        }
        #[kani::proof]
        #[kani::stub(crate::vec::grow_for_push, grow_for_push_precondition)]
        #[kani::stub(crate::storage::deallocate, deallocate)]
        fn closure_push_establishes_the_local_facts() {
            every_type!(push_case);
            push_run(
                closure_owner::<(), _, _>(Unmetered, LengthLimit::new(kani::any())),
                (),
                true,
            );
            push_run(closure_owner::<(), _, _>(Unmetered, Unlimited), (), true);
        }
    }
}
