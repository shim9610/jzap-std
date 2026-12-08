//! Charge invariant of the Box owners (issue #16, unit 2; docs/premise-proofs.md,
//! rule "Pinned ownership induction" (b)). Each harness runs the real product
//! function with the real ledger (no stub): a constructor charges exactly the
//! owner's bytes to the ledger its policy names, or leaves the ledger unchanged
//! on failure; a writer keeps the bytes and the ledger; a release returns
//! exactly the owner's bytes. Every harness releases what it built and checks
//! that the committed bytes are back at their start. No harness assumes
//! anything; the assertions and bodies are pinned by scripts/charge_closure.py.
//! Instantiations: T = () and T = u64; slice lengths 0, 1 and 3; the policy
//! Budget::Limited over an arbitrary local ledger (an arbitrary limit after an
//! arbitrary prior retained charge), and OwnedBudget for try_new_in. The
//! consuming functions (step 5) use the same instantiations, fixed short
//! strings, and a 264-byte `Big` value for the sized `try_clone_from`
//! replacement; the OS-string and path harnesses need the `std` feature.
use super::*;
use crate::TryClone;
use crate::budget::{MemoryBudget, OwnedBudget};
use crate::init::InitSlot;
use core::ffi::CStr;
use core::mem::{MaybeUninit, size_of};

fn local() -> MemoryBudget {
    let ledger = MemoryBudget::new(kani::any());
    if let Ok(r) = ledger.reserve(kani::any()) {
        r.commit().retain();
    }
    ledger
}

fn committed(ledger: Accounting<'_>) -> usize {
    match ledger {
        Accounting::Unmetered => 0,
        Accounting::Local(b) => b.occupied(),
        Accounting::Concurrent(b) => b.used(),
    }
}

fn try_new_in<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    match Box::try_new_in(kani::any::<T>(), policy) {
        Ok(owner) => {
            kani::cover!(true, "constructed");
            assert!(committed(ledger) == before + size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            assert!(Box::allocation_layout(&owner).size() == size_of::<T>());
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

fn try_init_in<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    let fail: bool = kani::any();
    let value: T = kani::any();
    let result = Box::try_init_in(policy, |slot: &mut InitSlot<'_, T>| {
        assert!(committed(ledger) == before + size_of::<T>());
        if fail {
            Err(())
        } else {
            slot.write(value).map_err(|_| ())
        }
    });
    match result {
        Ok(owner) => {
            kani::cover!(true, "constructed");
            assert!(committed(ledger) == before + size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

fn try_clone<T: kani::Arbitrary + TryClone, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    if let Ok(source) = Box::try_new_in(kani::any::<T>(), policy) {
        let middle = committed(ledger);
        match source.try_clone() {
            Ok(copy) => {
                kani::cover!(true, "cloned");
                assert!(committed(ledger) == middle + size_of::<T>());
                assert!(Box::policy(&copy).budget().same_domain(ledger));
                drop(copy);
            }
            Err(_) => assert!(committed(ledger) == middle),
        }
        assert!(committed(ledger) == middle);
        drop(source);
    }
    assert!(committed(ledger) == before);
}

fn try_new_uninit_in<T, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    let zeroed: bool = kani::any();
    let result = if zeroed {
        Box::<T, P>::try_new_zeroed_in(policy)
    } else {
        Box::<T, P>::try_new_uninit_in(policy)
    };
    match result {
        Ok(owner) => {
            kani::cover!(true, "constructed");
            assert!(committed(ledger) == before + size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            assert!(Box::allocation_layout(&owner).size() == size_of::<MaybeUninit<T>>());
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

fn try_from_std_in<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    match Box::try_from_std_in(alloc::boxed::Box::new(kani::any::<T>()), policy) {
        Ok(owner) => {
            kani::cover!(true, "adopted");
            assert!(committed(ledger) == before + size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

fn empty_in<T, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    let owner = Box::<[T], P>::empty_in(policy);
    kani::cover!(true, "constructed");
    assert!(committed(ledger) == before);
    assert!(Box::policy(&owner).budget().same_domain(ledger));
    assert!(Box::allocation_layout(&owner).size() == 0);
    drop(owner);
    assert!(committed(ledger) == before);
}

fn try_init_slice_in<T: kani::Arbitrary, const N: usize, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let fail_at: usize = kani::any();
    let result =
        Box::<[T], P>::try_init_slice_in(N, policy, |index, slot: &mut InitSlot<'_, T>| {
            assert!(committed(ledger) == before + N * size_of::<T>());
            if index == fail_at {
                Err(())
            } else {
                slot.write(kani::any()).map_err(|_| ())
            }
        });
    match result {
        Ok(owner) => {
            kani::cover!(true, "constructed");
            assert!(committed(ledger) == before + N * size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            assert!(Box::allocation_layout(&owner).size() == N * size_of::<T>());
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

fn try_copy_from_slice_in<T: kani::Arbitrary + Copy, const N: usize, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let source: [T; N] = kani::any();
    match Box::<[T], P>::try_copy_from_slice_in(&source, policy) {
        Ok(owner) => {
            kani::cover!(true, "constructed");
            assert!(committed(ledger) == before + N * size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            assert!(Box::allocation_layout(&owner).size() == N * size_of::<T>());
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

fn try_new_uninit_slice_in<T, const N: usize, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let zeroed: bool = kani::any();
    let result = if zeroed {
        Box::<[T], P>::try_new_zeroed_slice_in(N, policy)
    } else {
        Box::<[T], P>::try_new_uninit_slice_in(N, policy)
    };
    match result {
        Ok(owner) => {
            kani::cover!(true, "constructed");
            assert!(committed(ledger) == before + N * size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            assert!(Box::allocation_layout(&owner).size() == N * size_of::<T>());
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

fn try_from_std_vec_in<T: kani::Arbitrary, const L: usize, const C: usize, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let mut source = alloc::vec::Vec::with_capacity(C);
    for _ in 0..L {
        source.push(kani::any::<T>());
    }
    match Box::<[T], P>::try_from_std_vec_in(source, policy) {
        Ok(owner) => {
            kani::cover!(true, "adopted");
            assert!(committed(ledger) == before + L * size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            assert!(Box::allocation_layout(&owner).size() == L * size_of::<T>());
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

// The charge invariant of one live Box whose charge is the only one above
// `base`: exactly its allocation bytes are committed on the ledger, and its
// policy names that ledger.
fn charged<T: ?Sized, P: AllocationPolicy>(owner: &Box<T, P>, ledger: Accounting<'_>, base: usize) {
    assert!(committed(ledger) == base + Box::allocation_layout(owner).size());
    assert!(Box::policy(owner).budget().same_domain(ledger));
}

// An unmetered owner names no ledger, so it holds no charge.
fn uncharged<T: ?Sized>(owner: &Box<T>) {
    assert!(
        Box::policy(owner)
            .budget()
            .same_domain(Accounting::Unmetered)
    );
}

// into_inner: the value leaves; the guard releases exactly the allocation.
fn into_inner<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    if let Ok(owner) = Box::try_new_in(kani::any::<T>(), policy) {
        charged(&owner, ledger, before);
        let _value: T = Box::into_inner(owner);
        kani::cover!(true, "taken out");
        assert!(committed(ledger) == before);
    }
    assert!(committed(ledger) == before);
}

// into_boxed_slice and try_into_array: the charge moves between owners of the
// same allocation; a refused conversion returns the owner with its charge.
fn into_boxed_slice<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    if let Ok(owner) = Box::try_new_in(kani::any::<T>(), policy) {
        let slice = Box::into_boxed_slice(owner);
        assert!(slice.len() == 1);
        assert!(Box::allocation_layout(&slice).size() == size_of::<T>());
        charged(&slice, ledger, before);
        let refused = slice.try_into_array::<2>();
        assert!(refused.is_err());
        if let Err(slice) = refused {
            charged(&slice, ledger, before);
            let array = slice.try_into_array::<1>();
            assert!(array.is_ok());
            if let Ok(array) = array {
                kani::cover!(true, "converted");
                charged(&array, ledger, before);
                drop(array);
            }
        }
    }
    assert!(committed(ledger) == before);
}

// take and write: the allocation and its charge stay with the uninitialized
// owner, then with the written one.
fn take_and_write<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    if let Ok(owner) = Box::try_new_in(kani::any::<T>(), policy) {
        let (value, storage) = Box::take(owner);
        charged(&storage, ledger, before);
        let owner = Box::write(storage, value);
        kani::cover!(true, "written");
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

// assume_init (sized and slice): every value is written first, then the
// charge moves to the initialized owner.
fn assume_init<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    if let Ok(mut storage) = Box::<T, P>::try_new_uninit_in(policy) {
        storage.write(kani::any::<T>());
        // SAFETY: the value was written just above.
        let owner = unsafe { Box::<MaybeUninit<T>, P>::assume_init(storage) };
        kani::cover!(true, "initialized");
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

fn assume_init_slice<T: kani::Arbitrary, const N: usize, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    if let Ok(mut storage) = Box::<[T], P>::try_new_uninit_slice_in(N, policy) {
        for slot in storage.as_mut_slice() {
            slot.write(kani::any::<T>());
        }
        // SAFETY: every element was written just above.
        let owner = unsafe { Box::<[MaybeUninit<T>], P>::assume_init(storage) };
        kani::cover!(true, "initialized");
        assert!(owner.len() == N);
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

// leak keeps the charge with the leaked allocation, as documented; the
// harness takes it back with the same ledger and releases it.
fn leak<T: kani::Arbitrary>(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(owner) = Box::try_new_in(kani::any::<T>(), Budget::Limited(budget)) {
        let value: &mut T = Box::leak(owner);
        kani::cover!(true, "leaked");
        assert!(committed(ledger) == before + size_of::<T>());
        // SAFETY: the leaked allocation is uniquely owned and its charge is on this ledger.
        let owner = unsafe { Box::from_raw_parts(NonNull::from(value), Budget::Limited(budget)) };
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

// The unmetered conversions (into_raw, from_raw, into_std, from_std,
// into_std_vec): no ledger is named before or after.
fn unmetered<T: kani::Arbitrary>() {
    if let Ok(owner) = Box::try_new(kani::any::<T>()) {
        let raw = Box::into_raw(owner);
        // SAFETY: the pointer came from into_raw of an unmetered Box, used once.
        let owner = unsafe { Box::<T>::from_raw(raw) };
        uncharged(&owner);
        let owner = Box::from_std(Box::into_std(owner));
        uncharged(&owner);
        let slice = Box::into_boxed_slice(owner);
        uncharged(&slice);
        let std = slice.into_std_vec();
        kani::cover!(std.len() == 1, "converted");
    }
}

// The owned slice iterator holds the charge until its Drop releases it.
fn into_iter<T: kani::Arbitrary + Copy, const N: usize, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let source: [T; N] = kani::any();
    if let Ok(owner) = Box::<[T], P>::try_copy_from_slice_in(&source, policy) {
        let mut iter = owner.into_iter();
        assert!(committed(ledger) == before + N * size_of::<T>());
        let first = iter.next();
        assert!(first.is_some() == (N > 0));
        kani::cover!(true, "iterated");
        assert!(committed(ledger) == before + N * size_of::<T>());
        drop(iter);
    }
    assert!(committed(ledger) == before);
}

// Box<str>: empty_in, try_from_str_in, into_bytes, try_from_utf8 (valid and
// arbitrary bytes), all through from_utf8_unchecked.
fn str_conversions(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let empty = Box::<str, _>::empty_in(Budget::Limited(budget));
    charged(&empty, ledger, before);
    drop(empty);
    if let Ok(text) = Box::<str, _>::try_from_str_in("ab", Budget::Limited(budget)) {
        assert!(text.len() == 2);
        charged(&text, ledger, before);
        let bytes = text.into_bytes();
        charged(&bytes, ledger, before);
        let text = Box::<str, _>::try_from_utf8(bytes);
        assert!(text.is_ok());
        if let Ok(text) = text {
            kani::cover!(true, "valid");
            charged(&text, ledger, before);
            drop(text);
        }
    }
    let raw: [u8; 2] = kani::any();
    if let Ok(bytes) = Box::<[u8], _>::try_copy_from_slice_in(&raw, Budget::Limited(budget)) {
        match Box::<str, _>::try_from_utf8(bytes) {
            Ok(text) => {
                kani::cover!(true, "checked");
                charged(&text, ledger, before);
                drop(text);
            }
            Err(rejected) => {
                kani::cover!(true, "refused");
                charged(&rejected.value, ledger, before);
                drop(rejected);
            }
        }
    }
    assert!(committed(ledger) == before);
}

// try_from_std_string_in: the adopted bytes (shrunk from capacity `C`) move to
// the Box<str>; a refusal returns the String and leaves the ledger.
fn str_from_std_string<const C: usize>(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let mut source = alloc::string::String::with_capacity(C);
    source.push_str("ab");
    match Box::<str, _>::try_from_std_string_in(source, Budget::Limited(budget)) {
        Ok(text) => {
            kani::cover!(true, "adopted");
            assert!(text.len() == 2);
            charged(&text, ledger, before);
            drop(text);
        }
        Err(rejected) => {
            assert!(committed(ledger) == before);
            assert!(rejected.value.len() == 2);
        }
    }
    assert!(committed(ledger) == before);
}

// try_from_fallible_chars_in and try_from_fallible_texts_in (Buffer, then
// from_utf8_unchecked).
// Returns whether the text was collected (false: refused, ledger unchanged).
fn str_from_chars<const N: usize>(budget: &MemoryBudget, source: [char; N], bytes: usize) -> bool {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let collected = match Box::<str, _>::try_from_fallible_chars_in(
        crate::iter::from_std(source),
        Budget::Limited(budget),
    ) {
        Ok(text) => {
            assert!(text.len() == bytes);
            charged(&text, ledger, before);
            drop(text);
            true
        }
        Err(_) => {
            assert!(committed(ledger) == before);
            false
        }
    };
    assert!(committed(ledger) == before);
    collected
}

// A ledger of a fixed limit after a fixed prior retained charge. The chars
// collector ran CBMC out of memory over an arbitrary (and an arbitrary u8)
// limit, so its harness lists concrete ledger states instead.
fn fixed(limit: usize, prior: usize) -> MemoryBudget {
    let ledger = MemoryBudget::new(limit);
    if let Ok(r) = ledger.reserve(prior) {
        r.commit().retain();
    }
    ledger
}

fn str_from_texts(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let source = crate::iter::from_std(["ab"]);
    match Box::<str, _>::try_from_fallible_texts_in(source, Budget::Limited(budget)) {
        Ok(text) => {
            kani::cover!(true, "collected");
            assert!(text.len() == 2);
            charged(&text, ledger, before);
            drop(text);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

// Box<CStr>: try_from_c_str_in, try_into_bytes_with_nul, try_from_bytes_with_nul
// (valid and arbitrary bytes), through from_bytes_unchecked.
fn c_str_conversions(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let source = CStr::from_bytes_with_nul(b"ab\0");
    assert!(source.is_ok());
    let Ok(source) = source else { return };
    if let Ok(text) = Box::<CStr, _>::try_from_c_str_in(source, Budget::Limited(budget)) {
        charged(&text, ledger, before);
        assert!(Box::allocation_layout(&text).size() == 3);
        let bytes = text.try_into_bytes_with_nul();
        assert!(bytes.is_ok());
        if let Ok(bytes) = bytes {
            charged(&bytes, ledger, before);
            let text = Box::<CStr, _>::try_from_bytes_with_nul(bytes);
            assert!(text.is_ok());
            if let Ok(text) = text {
                kani::cover!(true, "valid");
                charged(&text, ledger, before);
                drop(text);
            }
        }
    }
    let raw: [u8; 3] = kani::any();
    if let Ok(bytes) = Box::<[u8], _>::try_copy_from_slice_in(&raw, Budget::Limited(budget)) {
        match Box::<CStr, _>::try_from_bytes_with_nul(bytes) {
            Ok(text) => {
                kani::cover!(true, "checked");
                charged(&text, ledger, before);
                drop(text);
            }
            Err(rejected) => {
                kani::cover!(true, "refused");
                charged(&rejected.value, ledger, before);
                drop(rejected);
            }
        }
    }
    assert!(committed(ledger) == before);
}

// try_clone_from with a replacement (`*self = replacement`): the new owner is
// charged before the old one is released; on refusal both are unchanged.
// `target` and `source` are live owners on the same ledger above `before`.
fn replaced<T: ?Sized, P: AllocationPolicy>(
    target: &mut Box<T, P>,
    source: &Box<T, P>,
    ledger: Accounting<'_>,
    before: usize,
) where
    Box<T, P>: TryClone,
{
    let source_bytes = Box::allocation_layout(source).size();
    charged(target, ledger, before + source_bytes);
    let result = target.try_clone_from(source);
    kani::cover!(result.is_ok(), "replaced");
    charged(target, ledger, before + source_bytes);
    if result.is_ok() {
        assert!(Box::allocation_layout(target).size() == source_bytes);
    }
}

// A value above the 256-byte staging bound without a copy witness, so the
// sized try_clone_from takes the replacement path.
struct Big([u8; 264]);
impl TryClone for Big {
    fn try_clone(&self) -> Result<Self, crate::Error> {
        Ok(Big(self.0))
    }
}

fn try_clone_from_sized(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(mut target) = Box::try_new_in(Big([0; 264]), Budget::Limited(budget)) {
        if let Ok(source) = Box::try_new_in(Big([1; 264]), Budget::Limited(budget)) {
            replaced(&mut target, &source, ledger, before);
            drop(source);
        }
        charged(&target, ledger, before);
        drop(target);
    }
    assert!(committed(ledger) == before);
}

fn try_clone_from_slice<const M: usize, const N: usize>(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let (old, new): ([u64; M], [u64; N]) = (kani::any(), kani::any());
    if let Ok(mut target) = Box::<[u64], _>::try_copy_from_slice_in(&old, Budget::Limited(budget)) {
        if let Ok(source) = Box::<[u64], _>::try_copy_from_slice_in(&new, Budget::Limited(budget)) {
            replaced(&mut target, &source, ledger, before);
            drop(source);
        }
        charged(&target, ledger, before);
        drop(target);
    }
    assert!(committed(ledger) == before);
}

fn try_clone_from_str(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(mut target) = Box::<str, _>::try_from_str_in("a", Budget::Limited(budget)) {
        if let Ok(source) = Box::<str, _>::try_from_str_in("bc", Budget::Limited(budget)) {
            replaced(&mut target, &source, ledger, before);
            drop(source);
        }
        charged(&target, ledger, before);
        drop(target);
    }
    assert!(committed(ledger) == before);
}

fn try_clone_from_c_str(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let (old, new) = (
        CStr::from_bytes_with_nul(b"a\0"),
        CStr::from_bytes_with_nul(b"bc\0"),
    );
    assert!(old.is_ok() && new.is_ok());
    let (Ok(old), Ok(new)) = (old, new) else {
        return;
    };
    if let Ok(mut target) = Box::<CStr, _>::try_from_c_str_in(old, Budget::Limited(budget)) {
        if let Ok(source) = Box::<CStr, _>::try_from_c_str_in(new, Budget::Limited(budget)) {
            replaced(&mut target, &source, ledger, before);
            drop(source);
        }
        charged(&target, ledger, before);
        drop(target);
    }
    assert!(committed(ledger) == before);
}

// call_with: the charge stays while the call runs and is released after it,
// whether the call drops the standard owner or returns it (accounting ends).
fn call_with_local<T: kani::Arbitrary>(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(owner) = Box::try_new_in(kani::any::<T>(), Budget::Limited(budget)) {
        let result = super::call_with(owner, |standard| {
            assert!(committed(ledger) == before + size_of::<T>());
            drop(standard);
            1u8
        });
        kani::cover!(result == 1, "called");
        assert!(committed(ledger) == before);
    }
    if let Ok(owner) = Box::try_new_in(kani::any::<T>(), Budget::Limited(budget)) {
        let kept = super::call_with(owner, |standard| standard);
        kani::cover!(true, "returned");
        assert!(committed(ledger) == before);
        drop(kept);
    }
    assert!(committed(ledger) == before);
}

// String is one Vec<u8> word: its raw parts and its boxed str carry that Vec's
// charge (String::into_raw_parts, then the trusted from_raw_parts with the same
// parts, then try_into_boxed_str through Box::from_utf8_unchecked).
fn string_conversions(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let mut text = crate::string::String::new_in(Budget::Limited(budget));
    let _ = text.try_push_str("ab");
    let capacity = text.capacity();
    assert!(committed(ledger) == before + capacity);
    let (ptr, len, cap, policy, limit) = text.into_raw_parts();
    assert!(cap == capacity);
    assert!(committed(ledger) == before + capacity);
    assert!(policy.budget().same_domain(ledger));
    // SAFETY: the parts come from into_raw_parts just above, unchanged.
    let text = unsafe { crate::string::String::from_raw_parts(ptr, len, cap, policy, limit) };
    match text.try_into_boxed_str() {
        Ok(boxed) => {
            kani::cover!(boxed.len() == len, "boxed");
            charged(&boxed, ledger, before);
            assert!(Box::allocation_layout(&boxed).size() == len);
            drop(boxed);
        }
        Err(rejected) => {
            assert!(committed(ledger) == before + rejected.value.capacity());
            drop(rejected);
        }
    }
    assert!(committed(ledger) == before);
}

// box_unsize: expansions written here (u64 to dyn Any, [T; N] to [T]) and the
// library's own expansion in into_slice; the charge stays with the owner.
fn unsize<T: kani::Arbitrary + core::any::Any>(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(owner) = Box::try_new_in(kani::any::<T>(), Budget::Limited(budget)) {
        let erased = crate::box_unsize!(owner => dyn core::any::Any);
        kani::cover!(true, "erased");
        charged(&erased, ledger, before);
        assert!(Box::allocation_layout(&erased).size() == size_of::<T>());
        drop(erased);
    }
    if let Ok(owner) = Box::try_new_in(kani::any::<[T; 2]>(), Budget::Limited(budget)) {
        let slice = crate::box_unsize!(owner => [T]);
        assert!(slice.len() == 2);
        charged(&slice, ledger, before);
        drop(slice);
    }
    if let Ok(owner) = Box::try_new_in(kani::any::<[T; 2]>(), Budget::Limited(budget)) {
        let slice = owner.into_slice();
        assert!(slice.len() == 2);
        charged(&slice, ledger, before);
        drop(slice);
    }
    assert!(committed(ledger) == before);
}

// pin_box_unsize: a pinned [T; 2] to a pinned [T], then back to the Box.
fn pin_unsize<T: kani::Arbitrary + Unpin>(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(owner) = Box::try_new_in(kani::any::<[T; 2]>(), Budget::Limited(budget)) {
        let pinned = Box::into_pin(owner);
        let pinned = crate::pin_box_unsize!(pinned => [T]);
        let owner = pinned.into_inner();
        kani::cover!(owner.len() == 2, "repinned");
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

// Pinned (step 6 row bindings): into_pin keeps the Box's charge, as_ref and
// as_mut lend the value in place, into_inner returns the same owner, and a
// dropped Pinned releases exactly the allocation.
fn pinned<T: kani::Arbitrary + Unpin, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    if let Ok(owner) = Box::try_new_in(kani::any::<T>(), policy) {
        let mut pinned = Box::into_pin(owner);
        let _shared = pinned.as_ref();
        assert!(committed(ledger) == before + size_of::<T>());
        let _unique = pinned.as_mut();
        assert!(committed(ledger) == before + size_of::<T>());
        if kani::any() {
            let owner = pinned.into_inner();
            kani::cover!(true, "pinned and returned");
            charged(&owner, ledger, before);
            drop(owner);
        } else {
            kani::cover!(true, "pinned and dropped");
            drop(pinned);
        }
    }
    assert!(committed(ledger) == before);
}

// Pinned<T> (Unmetered): into_std and from_std move the handle only; the owner
// names no ledger before and after.
fn pinned_std<T: kani::Arbitrary + Unpin>() {
    if let Ok(owner) = Box::try_new(kani::any::<T>()) {
        uncharged(&owner);
        let pinned = Box::into_pin(owner);
        let std = pinned.into_std();
        let pinned = Pinned::from_std(std);
        let _shared = pinned.as_ref();
        let owner = pinned.into_inner();
        uncharged(&owner);
        kani::cover!(true, "through std");
    }
}

// downcast (the three in-library expansions: dyn Any, + Send, + Send + Sync):
// a refused downcast returns the owner with its charge, an accepted one moves
// the charge to the concrete owner.
macro_rules! downcast_case {
    ($budget:expr, $($bounds:tt)*) => {{
        let ledger = Accounting::Local($budget);
        let before = committed(ledger);
        if let Ok(owner) = Box::try_new_in(kani::any::<u64>(), Budget::Limited($budget)) {
            let erased = crate::box_unsize!(owner => dyn core::any::Any $($bounds)*);
            let refused = erased.downcast::<u32>();
            assert!(refused.is_err());
            if let Err(erased) = refused {
                charged(&erased, ledger, before);
                let accepted = erased.downcast::<u64>();
                assert!(accepted.is_ok());
                if let Ok(owner) = accepted {
                    kani::cover!(true, "downcast");
                    charged(&owner, ledger, before);
                    drop(owner);
                }
            }
        }
        assert!(committed(ledger) == before);
    }};
}

fn downcast_any(budget: &MemoryBudget) {
    downcast_case!(budget,);
    downcast_case!(budget, + Send);
    downcast_case!(budget, + Send + Sync);
}

#[derive(Debug)]
struct Fault(u64);
impl core::fmt::Display for Fault {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        f.write_str("fault")
    }
}
impl core::error::Error for Fault {}
#[derive(Debug)]
struct Other;
impl core::fmt::Display for Other {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        f.write_str("other")
    }
}
impl core::error::Error for Other {}

// error_downcast (the three in-library expansions): try_from_error_in (its own
// box_unsize expansion) and downcast, refused and accepted.
macro_rules! error_case {
    ($budget:expr, $($bounds:tt)*) => {{
        let ledger = Accounting::Local($budget);
        let before = committed(ledger);
        let built = Box::<dyn core::error::Error $($bounds)*, _>::try_from_error_in(
            Fault(kani::any()),
            Budget::Limited($budget),
        );
        if let Ok(erased) = built {
            charged(&erased, ledger, before);
            let refused = erased.downcast::<Other>();
            assert!(refused.is_err());
            if let Err(erased) = refused {
                charged(&erased, ledger, before);
                let accepted = erased.downcast::<Fault>();
                assert!(accepted.is_ok());
                if let Ok(owner) = accepted {
                    kani::cover!(true, "error downcast");
                    charged(&owner, ledger, before);
                    drop(owner);
                }
            }
        }
        assert!(committed(ledger) == before);
    }};
}

fn downcast_error(budget: &MemoryBudget) {
    error_case!(budget,);
    error_case!(budget, + Send);
    error_case!(budget, + Send + Sync);
}

#[cfg(feature = "std")]
use std::{
    ffi::{OsStr, OsString},
    path::{Path, PathBuf},
};

// Box<OsStr> and Box<Path>: try_from_os_str_in, Box<Path>::try_from_os_str,
// try_into_os_str (through the OsStr from_bytes_unchecked).
#[cfg(feature = "std")]
fn os_str_conversions(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(text) = Box::<OsStr, _>::try_from_os_str_in(OsStr::new("ab"), Budget::Limited(budget))
    {
        charged(&text, ledger, before);
        assert!(Box::allocation_layout(&text).size() == 2);
        let path = Box::<Path, _>::try_from_os_str(text);
        assert!(path.is_ok());
        if let Ok(path) = path {
            charged(&path, ledger, before);
            let text = path.try_into_os_str();
            assert!(text.is_ok());
            if let Ok(text) = text {
                kani::cover!(true, "converted");
                charged(&text, ledger, before);
                drop(text);
            }
        }
    }
    assert!(committed(ledger) == before);
}

// try_from_std_os_string_in and try_from_std_path_buf_in (adoption through
// try_from_std_vec_in, then from_bytes_unchecked and the Path conversion).
#[cfg(feature = "std")]
fn os_string_and_path_buf(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    match Box::<OsStr, _>::try_from_std_os_string_in(OsString::from("ab"), Budget::Limited(budget))
    {
        Ok(text) => {
            kani::cover!(true, "adopted");
            charged(&text, ledger, before);
            assert!(Box::allocation_layout(&text).size() == 2);
            drop(text);
        }
        Err(rejected) => {
            assert!(committed(ledger) == before);
            assert!(rejected.value.len() == 2);
        }
    }
    match Box::<Path, _>::try_from_std_path_buf_in(PathBuf::from("ab"), Budget::Limited(budget)) {
        Ok(path) => {
            kani::cover!(true, "adopted path");
            charged(&path, ledger, before);
            assert!(Box::allocation_layout(&path).size() == 2);
            drop(path);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

#[cfg(feature = "std")]
fn try_clone_from_os_str(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(mut target) =
        Box::<OsStr, _>::try_from_os_str_in(OsStr::new("a"), Budget::Limited(budget))
    {
        if let Ok(source) =
            Box::<OsStr, _>::try_from_os_str_in(OsStr::new("bc"), Budget::Limited(budget))
        {
            replaced(&mut target, &source, ledger, before);
            drop(source);
        }
        charged(&target, ledger, before);
        drop(target);
    }
    assert!(committed(ledger) == before);
}

#[cfg(feature = "std")]
fn try_clone_from_path(budget: &MemoryBudget) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Ok(mut target) =
        Box::<Path, _>::try_from_path_in(Path::new("a"), Budget::Limited(budget))
    {
        if let Ok(source) =
            Box::<Path, _>::try_from_path_in(Path::new("bc"), Budget::Limited(budget))
        {
            replaced(&mut target, &source, ledger, before);
            drop(source);
        }
        charged(&target, ledger, before);
        drop(target);
    }
    assert!(committed(ledger) == before);
}

// Strong::try_from_box_with (owner approval of 2026-12-08): the payload moves
// to a shared allocation charged on `shared` with exactly its control layout,
// and the Box's charge on `budget` is released (into_raw_parts, then
// storage::deallocate). A refusal returns the Box with its charge and leaves the
// shared ledger unchanged. `base` is the Box ledger before the Box was built.
fn from_box_with<T: ?Sized, C: crate::shared::count::Counter>(
    owner: Box<T, Budget<'_>>,
    budget: &MemoryBudget,
    base: usize,
    shared: &MemoryBudget,
) {
    let ledger = Accounting::Local(budget);
    let pool = Accounting::Local(shared);
    let start = committed(pool);
    charged(&owner, ledger, base);
    let value = core::alloc::Layout::for_value(owner.as_ref());
    let control =
        crate::shared::allocation_layout::<C, Budget<'_>>(value).map(|(layout, _)| layout.size());
    match crate::shared::Strong::<T, C, Budget<'_>>::try_from_box_with(
        owner,
        Budget::Limited(shared),
    ) {
        Ok(strong) => {
            kani::cover!(true, "converted");
            assert!(committed(ledger) == base);
            assert!(control == Ok(committed(pool) - start));
            drop(strong);
            assert!(committed(pool) == start);
        }
        Err(refused) => {
            kani::cover!(true, "refused");
            charged(&refused.value, ledger, base);
            assert!(committed(pool) == start);
            drop(refused);
        }
    }
    assert!(committed(ledger) == base);
    assert!(committed(pool) == start);
}

// Rc<u64> or Arc<u64> (by `C`) from a Box on a fixed ledger (4096, 0), into a
// shared ledger of the given fixed limit.
fn from_box_fixed<C: crate::shared::count::Counter>(limit: usize) {
    let budget = fixed(4096, 0);
    let shared = fixed(limit, 0);
    if let Ok(owner) = Box::try_new_in(kani::any::<u64>(), Budget::Limited(&budget)) {
        from_box_with::<u64, C>(owner, &budget, 0, &shared);
    }
    assert!(committed(Accounting::Local(&budget)) == 0);
}

// Rc<[u64]> of length 1 from a Box on a fixed ledger (4096, 0), into a shared
// ledger of the given fixed limit.
fn from_box_slice_fixed(limit: usize) {
    let budget = fixed(4096, 0);
    let shared = fixed(limit, 0);
    let values: [u64; 1] = kani::any();
    if let Ok(owner) = Box::<[u64], _>::try_copy_from_slice_in(&values, Budget::Limited(&budget)) {
        from_box_with::<[u64], crate::shared::count::LocalCount>(owner, &budget, 0, &shared);
    }
    assert!(committed(Accounting::Local(&budget)) == 0);
}

// Buffer: the charge follows the capacity layout through reserve (by push) and
// finish, and the Drop body returns it.
fn buffer_push_and_drop<T: kani::Arbitrary, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
    first: usize,
    second: usize,
) {
    let before = committed(ledger);
    let mut buffer = super::buffer::Buffer::<T, P>::new(policy);
    assert!(committed(ledger) == before);
    if buffer.push(kani::any(), first).is_ok() {
        kani::cover!(true, "pushed");
        assert!(committed(ledger) >= before);
    }
    let _ = buffer.push(kani::any(), second);
    drop(buffer);
    assert!(committed(ledger) == before);
}

fn buffer_push_and_finish<T: kani::Arbitrary, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
    hint: usize,
) {
    let before = committed(ledger);
    let mut buffer = super::buffer::Buffer::<T, P>::new(policy);
    let _ = buffer.push(kani::any(), hint);
    match buffer.finish() {
        Ok(owner) => {
            kani::cover!(owner.len() == 1, "finished");
            assert!(committed(ledger) == before + owner.len() * size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

fn buffer_append_and_finish<T: kani::Arbitrary + Copy, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let mut buffer = super::buffer::Buffer::<T, P>::new(policy);
    let values: [T; 2] = kani::any();
    let _ = buffer.append(&values);
    match buffer.finish() {
        Ok(owner) => {
            kani::cover!(owner.len() == 2, "finished");
            assert!(committed(ledger) == before + owner.len() * size_of::<T>());
            assert!(Box::policy(&owner).budget().same_domain(ledger));
            drop(owner);
        }
        Err(_) => assert!(committed(ledger) == before),
    }
    assert!(committed(ledger) == before);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_try_new_in_local() {
    let ledger = local();
    try_new_in::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_new_in::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_try_new_in_owned() {
    if let Ok(policy) = OwnedBudget::try_new(kani::any()) {
        if let Ok(r) = policy.reserve(kani::any()) {
            r.commit().retain();
        }
        if let (Ok(first), Ok(probe)) = (policy.try_clone(), policy.try_clone()) {
            kani::cover!(true, "owned policy");
            try_new_in::<(), _>(first, probe.budget());
            try_new_in::<u64, _>(policy, probe.budget());
        }
    }
}

#[kani::proof]
#[kani::unwind(5)]
fn box_try_init_in_local() {
    let ledger = local();
    try_init_in::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_init_in::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_try_clone_local() {
    let ledger = local();
    try_clone::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_clone::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_try_new_uninit_and_zeroed_in_local() {
    let ledger = local();
    try_new_uninit_in::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_new_uninit_in::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_try_from_std_in_local() {
    let ledger = local();
    try_from_std_in::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_from_std_in::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_slice_empty_in_local() {
    let ledger = local();
    empty_in::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    empty_in::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_slice_try_init_slice_in_local() {
    let ledger = local();
    try_init_slice_in::<(), 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_init_slice_in::<u64, 0, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_init_slice_in::<u64, 1, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_init_slice_in::<u64, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_slice_try_copy_from_slice_in_local() {
    let ledger = local();
    try_copy_from_slice_in::<(), 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_copy_from_slice_in::<u64, 0, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_copy_from_slice_in::<u64, 1, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_copy_from_slice_in::<u64, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_slice_try_new_uninit_and_zeroed_slice_in_local() {
    let ledger = local();
    try_new_uninit_slice_in::<(), 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_new_uninit_slice_in::<u64, 0, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_new_uninit_slice_in::<u64, 1, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_new_uninit_slice_in::<u64, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_slice_try_from_std_vec_in_local() {
    let ledger = local();
    try_from_std_vec_in::<(), 3, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_from_std_vec_in::<u64, 0, 0, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_from_std_vec_in::<u64, 1, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    try_from_std_vec_in::<u64, 3, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn buffer_push_and_drop_local() {
    let ledger = local();
    buffer_push_and_drop::<(), _>(
        Budget::Limited(&ledger),
        Accounting::Local(&ledger),
        kani::any(),
        kani::any(),
    );
    let ledger = local();
    buffer_push_and_drop::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger), 1, 3);
}

#[kani::proof]
#[kani::unwind(5)]
fn buffer_push_and_finish_local() {
    let ledger = local();
    buffer_push_and_finish::<(), _>(
        Budget::Limited(&ledger),
        Accounting::Local(&ledger),
        kani::any(),
    );
    let ledger = local();
    buffer_push_and_finish::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger), 3);
}

#[kani::proof]
#[kani::unwind(5)]
fn buffer_append_and_finish_local() {
    let ledger = local();
    buffer_append_and_finish::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    buffer_append_and_finish::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

// Step 5: the consuming Box functions.
#[kani::proof]
#[kani::unwind(5)]
fn box_into_inner_local() {
    let ledger = local();
    into_inner::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    into_inner::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_into_boxed_slice_and_array_local() {
    let ledger = local();
    into_boxed_slice::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    into_boxed_slice::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_take_and_write_local() {
    let ledger = local();
    take_and_write::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    take_and_write::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_assume_init_local() {
    let ledger = local();
    assume_init::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    assume_init::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    assume_init_slice::<(), 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    assume_init_slice::<u64, 0, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    assume_init_slice::<u64, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_leak_local() {
    let ledger = local();
    leak::<()>(&ledger);
    let ledger = local();
    leak::<u64>(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_unmetered_raw_and_std() {
    unmetered::<()>();
    unmetered::<u64>();
    if let Ok(text) = Box::<str>::try_from_str("ab") {
        uncharged(&text);
        let std = text.into_std_string();
        kani::cover!(std.len() == 2, "into std string");
    }
}

#[kani::proof]
#[kani::unwind(5)]
fn box_slice_into_iter_local() {
    let ledger = local();
    into_iter::<(), 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    into_iter::<u64, 0, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    into_iter::<u64, 1, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    into_iter::<u64, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_str_local() {
    let ledger = local();
    str_conversions(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_str_from_std_string_local() {
    let ledger = local();
    str_from_std_string::<2>(&ledger);
    let ledger = local();
    str_from_std_string::<3>(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_str_from_chars_local() {
    // One char at (limit, prior charge) = (16, 0). Adding a second, refusing
    // ledger state ((16, 16), or (16, 15) and (0, 0)) ran CBMC out of memory.
    let ledger = fixed(16, 0);
    let collected = str_from_chars(&ledger, ['a'], 1);
    kani::cover!(collected, "collected");
}

#[kani::proof]
#[kani::unwind(5)]
fn box_str_from_two_chars_local() {
    // 'a' then U+00E9 (3 bytes, through the growth path) at (16, 0) and (16, 14)
    // (the first byte is admitted, the growth to 3 bytes is refused).
    let ledger = fixed(16, 0);
    let collected = str_from_chars(&ledger, ['a', '\u{e9}'], 3);
    kani::cover!(collected, "collected");
    let ledger = fixed(16, 14);
    let collected = str_from_chars(&ledger, ['a', '\u{e9}'], 3);
    kani::cover!(!collected, "refused");
}

#[kani::proof]
#[kani::unwind(5)]
fn box_str_from_texts_local() {
    let ledger = local();
    str_from_texts(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_c_str_local() {
    let ledger = local();
    c_str_conversions(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_try_clone_from_local() {
    let ledger = local();
    try_clone_from_sized(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_slice_try_clone_from_local() {
    let ledger = local();
    try_clone_from_slice::<1, 2>(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_str_try_clone_from_local() {
    let ledger = local();
    try_clone_from_str(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_c_str_try_clone_from_local() {
    let ledger = local();
    try_clone_from_c_str(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_call_with_local() {
    let ledger = local();
    call_with_local::<()>(&ledger);
    let ledger = local();
    call_with_local::<u64>(&ledger);
}

#[cfg(feature = "std")]
#[kani::proof]
#[kani::unwind(5)]
fn box_os_str_local() {
    let ledger = local();
    os_str_conversions(&ledger);
}

#[cfg(feature = "std")]
#[kani::proof]
#[kani::unwind(5)]
fn box_os_string_and_path_buf_local() {
    let ledger = local();
    os_string_and_path_buf(&ledger);
}

#[cfg(feature = "std")]
#[kani::proof]
#[kani::unwind(5)]
fn box_os_str_try_clone_from_local() {
    let ledger = local();
    try_clone_from_os_str(&ledger);
}

#[cfg(feature = "std")]
#[kani::proof]
#[kani::unwind(5)]
fn box_path_try_clone_from_local() {
    let ledger = local();
    try_clone_from_path(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_string_conversions_local() {
    let ledger = local();
    string_conversions(&ledger);
}

// The macro bodies.
#[kani::proof]
#[kani::unwind(5)]
fn box_unsize_local() {
    let ledger = local();
    unsize::<()>(&ledger);
    let ledger = local();
    unsize::<u64>(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_pin_unsize_local() {
    let ledger = local();
    pin_unsize::<()>(&ledger);
    let ledger = local();
    pin_unsize::<u64>(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_pinned_local() {
    let ledger = local();
    pinned::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    pinned::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn box_pinned_unmetered_std() {
    pinned_std::<()>();
    pinned_std::<u64>();
}

#[kani::proof]
#[kani::unwind(5)]
fn box_downcast_local() {
    let ledger = local();
    downcast_any(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn box_error_downcast_local() {
    let ledger = local();
    downcast_error(&ledger);
}

// Strong::try_from_box_with over fixed ledgers: converted into a shared ledger
// of limit 4096, refused by one of limit 0.
#[kani::proof]
#[kani::unwind(5)]
fn strong_rc_try_from_box_with_fixed() {
    from_box_fixed::<crate::shared::count::LocalCount>(4096);
    from_box_fixed::<crate::shared::count::LocalCount>(0);
}

#[kani::proof]
#[kani::unwind(5)]
fn strong_rc_slice_try_from_box_with_fixed() {
    from_box_slice_fixed(4096);
    from_box_slice_fixed(0);
}

#[kani::proof]
#[kani::unwind(5)]
fn strong_arc_try_from_box_with_fixed() {
    from_box_fixed::<crate::shared::count::AtomicCount>(4096);
    from_box_fixed::<crate::shared::count::AtomicCount>(0);
}

// Strong::try_from_box_with for Rc<u64>, with an arbitrary local ledger for the
// Box and another for the shared allocation.
#[kani::proof]
#[kani::unwind(5)]
fn strong_try_from_box_with_local() {
    let budget = local();
    let shared = local();
    let base = committed(Accounting::Local(&budget));
    if let Ok(owner) = Box::try_new_in(kani::any::<u64>(), Budget::Limited(&budget)) {
        from_box_with::<u64, crate::shared::count::LocalCount>(owner, &budget, base, &shared);
    }
    assert!(committed(Accounting::Local(&budget)) == base);
}
