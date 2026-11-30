//! Determinism of `AllocationPolicy::budget` on the real policies (issue #16,
//! unit 2, owner decisions of 2026-11-30, third set). Two calls on one policy
//! value name the same ledger: the same `Accounting` variant with the same
//! pointer, with a ledger transition and a policy duplicate between the calls.
//! The assertions are pinned by scripts/policy_spec.py; every input is
//! `kani::any()` and no harness assumes anything.
use super::*;
use crate::budget::{Budget, Unmetered};
#[cfg(target_has_atomic = "ptr")]
use crate::budget::{ConcurrentBudget, ConcurrentMemoryBudget};

// A transition of the local ledger between the two calls: a reservation that is
// cancelled, committed and dropped, or committed and retained.
fn local_transition(ledger: &MemoryBudget) {
    if let Ok(r) = ledger.reserve(kani::any()) {
        if kani::any() {
            drop(r);
        } else if kani::any() {
            drop(r.commit());
        } else {
            r.commit().retain();
        }
    }
}

#[cfg(target_has_atomic = "ptr")]
fn concurrent_transition(ledger: &ConcurrentMemoryBudget) {
    if let Ok(r) = ledger.reserve(kani::any()) {
        if kani::any() {
            drop(r);
        } else if kani::any() {
            drop(r.commit());
        } else {
            r.commit().retain();
        }
    }
}

fn same(a: Accounting<'_>, b: Accounting<'_>) -> bool {
    match (a, b) {
        (Accounting::Unmetered, Accounting::Unmetered) => true,
        (Accounting::Local(x), Accounting::Local(y)) => core::ptr::eq(x, y),
        #[cfg(target_has_atomic = "ptr")]
        (Accounting::Concurrent(x), Accounting::Concurrent(y)) => core::ptr::eq(x, y),
        _ => false,
    }
}

#[kani::proof]
fn owned_budget_names_one_ledger_on_every_call() {
    match OwnedBudget::try_new(kani::any()) {
        Ok(policy) => {
            kani::cover!(true, "policy built");
            let first = policy.budget();
            local_transition(policy.ledger());
            let copy = policy.try_clone();
            let second = policy.budget();
            assert!(matches!(first, Accounting::Local(a) if core::ptr::eq(a, policy.ledger())));
            assert!(matches!(second, Accounting::Local(b) if core::ptr::eq(b, policy.ledger())));
            drop(copy);
        }
        Err(_) => {}
    }
}

#[cfg(target_has_atomic = "ptr")]
#[kani::proof]
fn owned_concurrent_budget_names_one_ledger_on_every_call() {
    match OwnedConcurrentBudget::try_new(kani::any()) {
        Ok(policy) => {
            kani::cover!(true, "policy built");
            let first = policy.budget();
            concurrent_transition(policy.ledger());
            let copy = policy.try_clone();
            let second = policy.budget();
            assert!(
                matches!(first, Accounting::Concurrent(a) if core::ptr::eq(a, policy.ledger()))
            );
            assert!(
                matches!(second, Accounting::Concurrent(b) if core::ptr::eq(b, policy.ledger()))
            );
            drop(copy);
        }
        Err(_) => {}
    }
}

#[kani::proof]
fn budget_and_unmetered_name_one_ledger_on_every_call() {
    let ledger = MemoryBudget::new(kani::any());
    let policy = if kani::any() {
        Budget::Limited(&ledger)
    } else {
        Budget::Unmetered
    };
    let first = policy.budget();
    local_transition(&ledger);
    let copy = policy.try_clone();
    let second = policy.budget();
    assert!(same(first, second));
    assert!(match policy {
        Budget::Limited(_) => matches!(second, Accounting::Local(b) if core::ptr::eq(b, &ledger)),
        Budget::Unmetered => matches!(second, Accounting::Unmetered),
    });
    drop(copy);
    let unmetered = Unmetered;
    let first = unmetered.budget();
    let second = unmetered.budget();
    assert!(matches!(first, Accounting::Unmetered) && matches!(second, Accounting::Unmetered));
}

#[cfg(target_has_atomic = "ptr")]
#[kani::proof]
fn concurrent_budget_names_one_ledger_on_every_call() {
    let ledger = ConcurrentMemoryBudget::new(kani::any());
    let policy = ConcurrentBudget(&ledger);
    let first = policy.budget();
    concurrent_transition(&ledger);
    let copy = policy.try_clone();
    let second = policy.budget();
    assert!(same(first, second));
    assert!(matches!(second, Accounting::Concurrent(b) if core::ptr::eq(b, &ledger)));
    drop(copy);
}

#[kani::proof]
fn reference_policies_name_one_ledger_on_every_call() {
    let ledger = MemoryBudget::new(kani::any());
    let policy = if kani::any() {
        Budget::Limited(&ledger)
    } else {
        Budget::Unmetered
    };
    let borrowed = &policy;
    let first = <&Budget<'_> as AllocationPolicy>::budget(&borrowed);
    local_transition(&ledger);
    let second = <&Budget<'_> as AllocationPolicy>::budget(&borrowed);
    assert!(same(first, second) && same(second, policy.budget()));
    match OwnedBudget::try_new(kani::any()) {
        Ok(owned) => {
            kani::cover!(true, "policy built");
            let borrowed = &owned;
            let first = <&OwnedBudget as AllocationPolicy>::budget(&borrowed);
            local_transition(owned.ledger());
            let second = <&OwnedBudget as AllocationPolicy>::budget(&borrowed);
            assert!(same(first, second) && same(second, owned.budget()));
        }
        Err(_) => {}
    }
}

#[cfg(target_has_atomic = "ptr")]
#[kani::proof]
fn reference_concurrent_policies_name_one_ledger_on_every_call() {
    let ledger = ConcurrentMemoryBudget::new(kani::any());
    let policy = ConcurrentBudget(&ledger);
    let borrowed = &policy;
    let first = <&ConcurrentBudget<'_> as AllocationPolicy>::budget(&borrowed);
    concurrent_transition(&ledger);
    let second = <&ConcurrentBudget<'_> as AllocationPolicy>::budget(&borrowed);
    assert!(same(first, second) && same(second, policy.budget()));
    match OwnedConcurrentBudget::try_new(kani::any()) {
        Ok(owned) => {
            kani::cover!(true, "policy built");
            let borrowed = &owned;
            let first = <&OwnedConcurrentBudget as AllocationPolicy>::budget(&borrowed);
            concurrent_transition(owned.ledger());
            let second = <&OwnedConcurrentBudget as AllocationPolicy>::budget(&borrowed);
            assert!(same(first, second) && same(second, owned.budget()));
        }
        Err(_) => {}
    }
}
