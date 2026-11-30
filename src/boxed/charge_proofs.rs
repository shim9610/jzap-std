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
//! arbitrary prior retained charge), and OwnedBudget for try_new_in.
use super::*;
use crate::TryClone;
use crate::budget::{MemoryBudget, OwnedBudget};
use crate::init::InitSlot;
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
