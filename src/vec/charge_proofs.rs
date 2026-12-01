//! Charge invariant of the Vec owner (issue #16, unit 2; docs/premise-proofs.md,
//! rule "Pinned ownership induction" (b), Vec step). Each harness runs the real
//! product functions with the real ledger (no stub): a constructor charges
//! exactly the owner's capacity layout to the ledger its policy names, or leaves
//! the ledger unchanged on failure; a growth, shrink, reallocation, exchange or
//! transfer keeps the committed bytes equal to the live owners' capacity
//! layouts; a release returns exactly the owner's bytes. Every harness releases
//! what it built and checks that the committed bytes are back at their start.
//! No harness assumes anything; the assertions and bodies are pinned by
//! scripts/charge_closure.py. Instantiations: T = () and T = u64 (arrays
//! `[u64; 2]`, `[(); 3]` and `[u64; 0]` for the flattening), the listed fixed
//! lengths and capacities, the policy Budget::Limited over an arbitrary local
//! ledger (an arbitrary limit after an arbitrary prior retained charge),
//! OwnedBudget for the std adoption, and Unmetered for `Vec::new`.
use super::*;
use crate::budget::{MemoryBudget, OwnedBudget};
use core::mem::size_of;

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

// The charge invariant of one live owner whose charge is the only one above
// `base`: its capacity layout is `capacity * size_of::<T>()` bytes, exactly
// those bytes are committed on the ledger, and its policy names that ledger.
fn charged<T, P: AllocationPolicy, L: LengthPolicy>(
    owner: &Vec<T, P, L>,
    ledger: Accounting<'_>,
    base: usize,
) {
    assert!(owner.layout().size() == owner.capacity() * size_of::<T>());
    assert!(committed(ledger) == base + owner.layout().size());
    assert!(owner.policy.budget().same_domain(ledger));
}

fn new_in<T: kani::Arbitrary, L: LengthPolicy>(
    limit: L,
    ledger: Accounting<'_>,
    policy: Budget<'_>,
) {
    let before = committed(ledger);
    let mut owner = Vec::<T, _, _>::empty(policy, limit);
    kani::cover!(true, "constructed");
    assert!(owner.layout().size() == 0);
    charged(&owner, ledger, before);
    let _ = owner.try_push(kani::any());
    charged(&owner, ledger, before);
    drop(owner);
    assert!(committed(ledger) == before);
}

fn try_from_std_in<
    T: kani::Arbitrary,
    const N: usize,
    const C: usize,
    P: AllocationPolicy,
    L: LengthPolicy,
>(
    policy: P,
    limit: L,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let mut source = alloc::vec::Vec::with_capacity(C);
    for _ in 0..N {
        source.push(kani::any::<T>());
    }
    match Vec::try_from_std_in(source, policy, limit) {
        Ok(owner) => {
            kani::cover!(true, "adopted");
            assert!(owner.len() == N);
            charged(&owner, ledger, before);
            drop(owner);
        }
        Err(rejected) => {
            assert!(committed(ledger) == before);
            assert!(rejected.value.len() == N);
        }
    }
    assert!(committed(ledger) == before);
}

// Growth and shrink through try_reserve, try_reserve_exact, try_shrink_to and
// try_shrink_to_fit (resize_storage: allocate, growing and shrinking
// reallocate); a refusal keeps the charge.
fn reserve_and_shrink<T: kani::Arbitrary, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
    exact: usize,
    more: usize,
    keep: usize,
) {
    let before = committed(ledger);
    let mut owner = Vec::<T, P>::new_in(policy);
    if owner.try_reserve_exact(exact).is_ok() {
        kani::cover!(owner.capacity() >= exact, "allocated");
    }
    charged(&owner, ledger, before);
    let _ = owner.try_push(kani::any());
    charged(&owner, ledger, before);
    let _ = owner.try_reserve(more);
    charged(&owner, ledger, before);
    let _ = owner.try_shrink_to(keep);
    charged(&owner, ledger, before);
    let _ = owner.try_shrink_to_fit();
    charged(&owner, ledger, before);
    drop(owner);
    assert!(committed(ledger) == before);
}

// try_push from an exact capacity: grow_for_push allocates, then reallocates.
fn push<T: kani::Arbitrary, P: AllocationPolicy, L: LengthPolicy>(
    policy: P,
    limit: L,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let mut owner = Vec::<T, P, L>::empty(policy, limit);
    let _ = owner.try_push(kani::any());
    charged(&owner, ledger, before);
    let _ = owner.try_push(kani::any());
    charged(&owner, ledger, before);
    let _ = owner.try_push(kani::any());
    kani::cover!(owner.len() == owner.max_len().min(3), "pushed");
    charged(&owner, ledger, before);
    drop(owner);
    assert!(committed(ledger) == before);
}

// The exchange of storage words between two owners of one ledger.
fn reuse_larger_buffer<T: kani::Arbitrary, P: AllocationPolicy + TryClone>(
    policy: P,
    ledger: Accounting<'_>,
    first: usize,
    second: usize,
) {
    let before = committed(ledger);
    if let (Ok(a), Ok(b)) = (policy.try_clone(), policy.try_clone()) {
        let mut receiver = Vec::<T, P>::new_in(a);
        let mut other = Vec::<T, P>::new_in(b);
        for _ in 0..first {
            let _ = receiver.try_push(kani::any());
        }
        for _ in 0..second {
            let _ = other.try_push(kani::any());
        }
        let total = receiver.layout().size() + other.layout().size();
        assert!(committed(ledger) == before + total);
        if let Ok(true) = receiver.try_reuse_larger_buffer(&mut other) {
            kani::cover!(true, "exchanged");
        }
        let total = receiver.layout().size() + other.layout().size();
        assert!(committed(ledger) == before + total);
        assert!(receiver.policy.budget().same_domain(ledger));
        assert!(other.policy.budget().same_domain(ledger));
        drop(other);
        charged(&receiver, ledger, before);
        drop(receiver);
    }
    drop(policy);
    assert!(committed(ledger) == before);
}

// try_clone_from: an equal length copies in place; another length builds a
// replacement, exchanges it (mem::swap) and drops the old storage.
fn clone_from<P: AllocationPolicy + TryClone>(
    policy: P,
    ledger: Accounting<'_>,
    first: usize,
    second: usize,
) {
    let before = committed(ledger);
    if let (Ok(a), Ok(b)) = (policy.try_clone(), policy.try_clone()) {
        let mut target = Vec::<u64, P>::new_in(a);
        let mut source = Vec::<u64, P>::new_in(b);
        for _ in 0..first {
            let _ = target.try_push(kani::any());
        }
        for _ in 0..second {
            let _ = source.try_push(kani::any());
        }
        // The source's charge stays beside the target's.
        let others = before + source.layout().size();
        charged(&target, ledger, others);
        if target.try_clone_from(&source).is_ok() {
            kani::cover!(target.len() == source.len(), "cloned");
        }
        charged(&target, ledger, others);
        drop(target);
        charged(&source, ledger, before);
        drop(source);
    }
    drop(policy);
    assert!(committed(ledger) == before);
}

// IntoIter::try_clone_from exchanges whole iterators (and their Vec owners).
fn into_iter_clone_from<P: AllocationPolicy + TryClone>(
    policy: P,
    ledger: Accounting<'_>,
    first: usize,
    second: usize,
) {
    let before = committed(ledger);
    if let (Ok(a), Ok(b)) = (policy.try_clone(), policy.try_clone()) {
        let mut target = Vec::<u64, P>::new_in(a);
        let mut source = Vec::<u64, P>::new_in(b);
        for _ in 0..first {
            let _ = target.try_push(kani::any());
        }
        for _ in 0..second {
            let _ = source.try_push(kani::any());
        }
        let total = target.layout().size() + source.layout().size();
        assert!(committed(ledger) == before + total);
        let (first, second) = (target, source);
        let mut target = first.into_iter();
        let source = second.into_iter();
        if target.try_clone_from(&source).is_ok() {
            kani::cover!(target.len() == source.len(), "cloned");
        }
        drop(target);
        drop(source);
    }
    drop(policy);
    assert!(committed(ledger) == before);
}

// into_raw_parts transfers the charge out; from_raw_parts takes it back.
fn raw_parts<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    let mut owner = Vec::<T, P>::new_in(policy);
    let _ = owner.try_push(kani::any());
    let bytes = owner.layout().size();
    let (ptr, len, cap, policy, limit) = owner.into_raw_parts();
    kani::cover!(len == 1, "extracted");
    assert!(cap * size_of::<T>() == bytes);
    assert!(committed(ledger) == before + bytes);
    assert!(policy.budget().same_domain(ledger));
    // SAFETY: the parts just extracted, unchanged.
    let owner = unsafe { Vec::<T, P>::from_raw_parts(ptr, len, cap, policy, limit) };
    charged(&owner, ledger, before);
    drop(owner);
    assert!(committed(ledger) == before);
}

// into_std releases exactly the capacity bytes; the std owner frees the storage.
fn into_std<T: kani::Arbitrary, P: AllocationPolicy>(policy: P, ledger: Accounting<'_>) {
    let before = committed(ledger);
    let mut owner = Vec::<T, P>::new_in(policy);
    let _ = owner.try_push(kani::any());
    charged(&owner, ledger, before);
    let len = owner.len();
    let std = owner.into_std();
    kani::cover!(std.len() == 1, "released");
    assert!(std.len() == len);
    assert!(committed(ledger) == before);
    drop(std);
    assert!(committed(ledger) == before);
}

// leak keeps the charge (documented); raw recovery with the original capacity
// and policy returns it.
fn leak<T: kani::Arbitrary>(ledger: &MemoryBudget) {
    let before = committed(Accounting::Local(ledger));
    let mut owner = Vec::<T, _>::new_in(Budget::Limited(ledger));
    let _ = owner.try_push(kani::any());
    let bytes = owner.layout().size();
    let cap = owner.capacity();
    let slice = owner.leak();
    kani::cover!(slice.len() == 1, "leaked");
    assert!(committed(Accounting::Local(ledger)) == before + bytes);
    let len = slice.len();
    // SAFETY: the leaked storage with its original capacity and the same ledger.
    let owner = unsafe {
        Vec::<T, _>::from_raw_parts(
            NonNull::new_unchecked(slice.as_mut_ptr()),
            len,
            cap,
            Budget::Limited(ledger),
            Unlimited,
        )
    };
    charged(&owner, Accounting::Local(ledger), before);
    drop(owner);
    assert!(committed(Accounting::Local(ledger)) == before);
}

// try_into_flattened keeps the allocation and the charge.
fn flatten<T: kani::Arbitrary, const N: usize, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let mut owner = Vec::<[T; N], P>::new_in(policy);
    let _ = owner.try_push(kani::any());
    charged(&owner, ledger, before);
    match owner.try_into_flattened() {
        Ok(flat) => {
            kani::cover!(true, "flattened");
            charged(&flat, ledger, before);
            drop(flat);
        }
        Err(rejected) => charged(&rejected.value, ledger, before),
    }
    assert!(committed(ledger) == before);
}

// try_into_boxed_slice shrinks to the length and transfers the charge to a Box.
fn into_boxed_slice<T: kani::Arbitrary, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
    spare: usize,
) {
    let before = committed(ledger);
    let mut owner = Vec::<T, P>::new_in(policy);
    let _ = owner.try_reserve_exact(spare);
    let _ = owner.try_push(kani::any());
    charged(&owner, ledger, before);
    match owner.try_into_boxed_slice() {
        Ok(boxed) => {
            kani::cover!(boxed.len() == 1, "boxed");
            let bytes = crate::boxed::Box::allocation_layout(&boxed).size();
            assert!(bytes == boxed.len() * size_of::<T>());
            assert!(committed(ledger) == before + bytes);
            assert!(
                crate::boxed::Box::policy(&boxed)
                    .budget()
                    .same_domain(ledger)
            );
            drop(boxed);
        }
        Err(rejected) => charged(&rejected.value, ledger, before),
    }
    assert!(committed(ledger) == before);
}

// from_boxed_slice (the Box step): the Box's charge moves to the Vec with the
// same bytes and ledger, and the Vec's Drop releases it.
fn from_boxed_slice<T: kani::Arbitrary + Copy, const N: usize, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
) {
    let before = committed(ledger);
    let source: [T; N] = kani::any();
    if let Ok(boxed) = crate::boxed::Box::<[T], P>::try_copy_from_slice_in(&source, policy) {
        let bytes = crate::boxed::Box::allocation_layout(&boxed).size();
        assert!(committed(ledger) == before + bytes);
        let owner = Vec::from_boxed_slice(boxed);
        kani::cover!(true, "converted");
        assert!(owner.len() == N);
        assert!(owner.layout().size() == bytes);
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_new_unmetered() {
    let mut unit = Vec::<()>::new();
    let mut word = Vec::<u64>::new();
    kani::cover!(true, "constructed");
    charged(&unit, Accounting::Unmetered, 0);
    charged(&word, Accounting::Unmetered, 0);
    assert!(!unit.policy.budget().is_metered() && !word.policy.budget().is_metered());
    // Unmetered storage carries no charge: nothing is committed anywhere.
    let _ = unit.try_push(());
    let _ = word.try_push(kani::any());
    assert!(unit.layout().size() == 0);
    assert!(word.layout().size() == word.capacity() * size_of::<u64>());
    assert!(committed(word.policy.budget()) == 0);
    assert!(!unit.policy.budget().is_metered() && !word.policy.budget().is_metered());
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_new_in_local() {
    let ledger = local();
    new_in::<(), _>(
        Unlimited,
        Accounting::Local(&ledger),
        Budget::Limited(&ledger),
    );
    let ledger = local();
    new_in::<u64, _>(
        Unlimited,
        Accounting::Local(&ledger),
        Budget::Limited(&ledger),
    );
    let ledger = local();
    new_in::<u64, _>(
        LengthLimit::new(kani::any()),
        Accounting::Local(&ledger),
        Budget::Limited(&ledger),
    );
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_try_from_std_in_local() {
    let ledger = local();
    try_from_std_in::<(), 3, 3, _, _>(
        Budget::Limited(&ledger),
        Unlimited,
        Accounting::Local(&ledger),
    );
    let ledger = local();
    try_from_std_in::<u64, 0, 0, _, _>(
        Budget::Limited(&ledger),
        Unlimited,
        Accounting::Local(&ledger),
    );
    let ledger = local();
    try_from_std_in::<u64, 1, 3, _, _>(
        Budget::Limited(&ledger),
        Unlimited,
        Accounting::Local(&ledger),
    );
    let ledger = local();
    try_from_std_in::<u64, 3, 3, _, _>(
        Budget::Limited(&ledger),
        LengthLimit::new(kani::any()),
        Accounting::Local(&ledger),
    );
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_try_from_std_in_owned() {
    if let Ok(policy) = OwnedBudget::try_new(kani::any()) {
        if let Ok(r) = policy.reserve(kani::any()) {
            r.commit().retain();
        }
        if let (Ok(first), Ok(probe)) = (policy.try_clone(), policy.try_clone()) {
            kani::cover!(true, "owned policy");
            try_from_std_in::<(), 3, 3, _, _>(first, Unlimited, probe.budget());
            try_from_std_in::<u64, 1, 3, _, _>(policy, Unlimited, probe.budget());
        }
    }
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_reserve_and_shrink_local() {
    let ledger = local();
    reserve_and_shrink::<(), _>(
        Budget::Limited(&ledger),
        Accounting::Local(&ledger),
        kani::any(),
        kani::any(),
        kani::any(),
    );
    let ledger = local();
    reserve_and_shrink::<u64, _>(
        Budget::Limited(&ledger),
        Accounting::Local(&ledger),
        1,
        3,
        1,
    );
    let ledger = local();
    reserve_and_shrink::<u64, _>(
        Budget::Limited(&ledger),
        Accounting::Local(&ledger),
        3,
        0,
        0,
    );
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_try_push_local() {
    let ledger = local();
    push::<(), _, _>(
        Budget::Limited(&ledger),
        Unlimited,
        Accounting::Local(&ledger),
    );
    let ledger = local();
    push::<u64, _, _>(
        Budget::Limited(&ledger),
        LengthLimit::new(1),
        Accounting::Local(&ledger),
    );
    let ledger = local();
    push::<u64, _, _>(
        Budget::Limited(&ledger),
        Unlimited,
        Accounting::Local(&ledger),
    );
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_try_reuse_larger_buffer_local() {
    let ledger = local();
    reuse_larger_buffer::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger), 1, 2);
    let ledger = local();
    reuse_larger_buffer::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger), 1, 2);
}

// One harness per path: lengths (1, 1) and (1, 2) in one harness, and (1, 2)
// alone, ran CBMC out of memory. The replacement path is split into its two
// halves: the old storage released (1, 0) and the new storage charged (0, 1).
#[kani::proof]
#[kani::unwind(5)]
fn vec_try_clone_from_equal_local() {
    let ledger = local();
    clone_from(Budget::Limited(&ledger), Accounting::Local(&ledger), 1, 1);
}

#[kani::proof]
#[kani::unwind(6)]
fn vec_try_clone_from_release_local() {
    let ledger = local();
    clone_from(Budget::Limited(&ledger), Accounting::Local(&ledger), 1, 0);
}

#[kani::proof]
#[kani::unwind(6)]
fn vec_try_clone_from_charge_local() {
    let ledger = local();
    clone_from(Budget::Limited(&ledger), Accounting::Local(&ledger), 0, 1);
}

// Lengths (1, 2) and (0, 1) ran CBMC out of memory (the latter also with
// kissat); only (1, 0) is covered: an empty replacement, the exchange and the
// release of the old storage.
#[kani::proof]
#[kani::unwind(8)]
fn vec_into_iter_try_clone_from_release_local() {
    let ledger = local();
    into_iter_clone_from(Budget::Limited(&ledger), Accounting::Local(&ledger), 1, 0);
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_raw_parts_local() {
    let ledger = local();
    raw_parts::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    raw_parts::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_into_std_local() {
    let ledger = local();
    into_std::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    into_std::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_leak_local() {
    let ledger = local();
    leak::<()>(&ledger);
    let ledger = local();
    leak::<u64>(&ledger);
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_try_into_flattened_local() {
    let ledger = local();
    flatten::<(), 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    flatten::<u64, 0, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    flatten::<u64, 2, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_try_into_boxed_slice_local() {
    let ledger = local();
    into_boxed_slice::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger), 0);
    let ledger = local();
    into_boxed_slice::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger), 3);
}

#[kani::proof]
#[kani::unwind(5)]
fn vec_from_boxed_slice_local() {
    let ledger = local();
    from_boxed_slice::<(), 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    from_boxed_slice::<u64, 0, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
    let ledger = local();
    from_boxed_slice::<u64, 3, _>(Budget::Limited(&ledger), Accounting::Local(&ledger));
}
