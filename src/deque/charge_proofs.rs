//! Charge invariant of the VecDeque owner (issue #16, unit 2; docs/premise-proofs.md,
//! rule "Pinned ownership induction" (b), step 6). Each harness runs the real
//! product functions with the real ledger (no stub): a constructor charges
//! exactly the owner's capacity layout to the ledger its policy names, or leaves
//! the ledger unchanged on refusal; a growth, shrink, rearrangement, exchange or
//! conversion keeps the committed bytes equal to the live owners' capacity
//! layouts; a release returns exactly the owner's bytes. Every harness releases
//! what it built and checks that the committed bytes are back at their start.
//! No harness assumes anything; the assertions and bodies are pinned by
//! scripts/charge_closure.py. Instantiations: T = () and T = u64, the listed fixed
//! lengths, capacities and head positions (wrapped and unwrapped rings), the
//! policy Budget::Limited over an arbitrary local ledger, and OwnedBudget for
//! the std adoption.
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
    owner: &VecDeque<T, P, L>,
    ledger: Accounting<'_>,
    base: usize,
) {
    assert!(owner.cap.layout().size() == owner.capacity() * size_of::<T>());
    assert!(committed(ledger) == base + owner.cap.layout().size());
    assert!(owner.policy.budget().same_domain(ledger));
}

// A Vec's charge, read through its public capacity (the Vec fields are private
// to the vec module): capacity bytes above `base` on the ledger.
fn vec_charged<T, P: AllocationPolicy, L: LengthPolicy>(
    owner: &Vec<T, P, L>,
    ledger: Accounting<'_>,
    base: usize,
) {
    assert!(committed(ledger) == base + owner.capacity() * size_of::<T>());
}

// empty (new_in, with_limit_in), push at both ends (grow from nothing, then
// reallocations), Drop.
fn new_in<T: kani::Arbitrary>(budget: &MemoryBudget, limited: bool) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if limited {
        let mut owner = VecDeque::<T, _>::with_limit_in(kani::any(), Budget::Limited(budget));
        charged(&owner, ledger, before);
        let _ = owner.try_push_back(kani::any());
        charged(&owner, ledger, before);
        drop(owner);
    } else {
        let mut owner = VecDeque::<T, _>::new_in(Budget::Limited(budget));
        charged(&owner, ledger, before);
        let _ = owner.try_push_back(kani::any());
        charged(&owner, ledger, before);
        let _ = owner.try_push_front(kani::any());
        kani::cover!(owner.len() == 2, "pushed");
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

// A ring of capacity 3 holding 3 values: wrapped (head 2: one value at the end,
// two at the start) or unwrapped (head 0).
fn ring(budget: &MemoryBudget, wrapped: bool) -> Option<VecDeque<u64, Budget<'_>>> {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let mut owner = VecDeque::<u64, _>::try_with_capacity_in(3, Budget::Limited(budget)).ok()?;
    charged(&owner, ledger, before);
    assert!(owner.capacity() == 3);
    let (a, b, c) = (kani::any(), kani::any(), kani::any());
    let pushed = if wrapped {
        owner.try_push_back(a).is_ok()
            && owner.try_push_back(b).is_ok()
            && owner.try_push_front(c).is_ok()
    } else {
        owner.try_push_back(a).is_ok()
            && owner.try_push_back(b).is_ok()
            && owner.try_push_back(c).is_ok()
    };
    assert!(pushed);
    assert!(owner.capacity() == 3);
    assert!(owner.head.get() == if wrapped { 2 } else { 0 });
    charged(&owner, ledger, before);
    Some(owner)
}

// grow (try_reserve, try_reserve_exact) from a full ring of capacity 3: the
// reallocation and the rearrangement of a wrapped ring keep the charge equal
// to the new capacity layout; a refusal keeps the old charge.
fn grow(budget: &MemoryBudget, wrapped: bool, exact: bool) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Some(mut owner) = ring(budget, wrapped) {
        let result = if exact {
            owner.try_reserve_exact(2)
        } else {
            owner.try_reserve(1)
        };
        kani::cover!(result.is_ok(), "grown");
        kani::cover!(result.is_err(), "refused");
        if result.is_ok() {
            assert!(owner.capacity() > 3);
        } else {
            assert!(owner.capacity() == 3);
        }
        assert!(owner.len() == 3);
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

// try_shrink_to from a ring of capacity 3 holding 2 values (one popped): the
// moved (normalized) and unmoved cases, success and refusal.
fn shrink(budget: &MemoryBudget, wrapped: bool, front: bool) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    if let Some(mut owner) = ring(budget, wrapped) {
        let _ = if front {
            owner.pop_front()
        } else {
            owner.pop_back()
        };
        charged(&owner, ledger, before);
        let result = owner.try_shrink_to(0);
        kani::cover!(result.is_ok(), "shrunk");
        kani::cover!(result.is_err(), "refused");
        assert!(owner.len() == 2);
        charged(&owner, ledger, before);
        drop(owner);
    }
    assert!(committed(ledger) == before);
}

// try_clone: the copy-witness path (u64). The path without a copy witness
// (into_vec, try_extend_cloned, from_vec) ran CBMC out of memory.
// Returns whether the copy was made (false: refused, ledger unchanged).
fn clone<T: crate::TryClone + Copy>(budget: &MemoryBudget, value: T) -> bool {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let mut owner = VecDeque::<T, _>::new_in(Budget::Limited(budget));
    let _ = owner.try_push_back(value);
    charged(&owner, ledger, before);
    let middle = committed(ledger);
    let copied = match owner.try_clone() {
        Ok(copy) => {
            assert!(copy.len() == owner.len());
            charged(&copy, ledger, middle);
            drop(copy);
            true
        }
        Err(_) => {
            assert!(committed(ledger) == middle);
            false
        }
    };
    charged(&owner, ledger, before);
    drop(owner);
    assert!(committed(ledger) == before);
    copied
}

// from_vec (the Vec's charge moves to the ring), a push that may wrap, into_vec
// (normalize, then the charge moves back to a Vec), into_std (released).
fn vec_round_trip<T: kani::Arbitrary>(budget: &MemoryBudget, wrap: bool) {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let mut values = Vec::<T, _>::new_in(Budget::Limited(budget));
    let _ = values.try_reserve_exact(3);
    let _ = values.try_push(kani::any());
    let _ = values.try_push(kani::any());
    vec_charged(&values, ledger, before);
    let mut owner = VecDeque::from_vec(values);
    charged(&owner, ledger, before);
    if wrap {
        let _ = owner.try_push_front(kani::any());
        charged(&owner, ledger, before);
    }
    let values = owner.into_vec();
    kani::cover!(true, "round trip");
    vec_charged(&values, ledger, before);
    let owner = VecDeque::from_vec(values);
    charged(&owner, ledger, before);
    let std = owner.into_std();
    assert!(committed(ledger) == before);
    drop(std);
    assert!(committed(ledger) == before);
}

// try_from_std_in: the std deque's storage (its own capacity, wrapped when
// `front` pushed at the front) is admitted to the ledger, becomes a Vec through
// Vec::from_raw_parts and then the ring; a refusal returns the std deque.
fn from_std<T: kani::Arbitrary, P: AllocationPolicy>(
    policy: P,
    ledger: Accounting<'_>,
    front: bool,
) {
    let before = committed(ledger);
    let mut source = alloc::collections::VecDeque::<T>::with_capacity(2);
    source.push_back(kani::any());
    if front {
        source.push_front(kani::any());
    }
    let len = source.len();
    match VecDeque::try_from_std_in(source, policy, Unlimited) {
        Ok(owner) => {
            kani::cover!(true, "adopted");
            assert!(owner.len() == len);
            charged(&owner, ledger, before);
            drop(owner);
        }
        Err(rejected) => {
            assert!(committed(ledger) == before);
            assert!(rejected.value.len() == len);
        }
    }
    assert!(committed(ledger) == before);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_new_unmetered() {
    let mut owner = VecDeque::<u64>::new();
    assert!(owner.policy.budget().same_domain(Accounting::Unmetered));
    let _ = owner.try_push_back(kani::any());
    kani::cover!(owner.len() == 1, "pushed");
    assert!(owner.cap.layout().size() == owner.capacity() * size_of::<u64>());
    let mut zst = VecDeque::<()>::new();
    let _ = zst.try_push_back(());
    assert!(zst.cap.layout().size() == 0);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_new_in_local() {
    let ledger = local();
    new_in::<()>(&ledger, false);
    let ledger = local();
    new_in::<u64>(&ledger, false);
    let ledger = local();
    new_in::<u64>(&ledger, true);
}

// A ledger of a fixed limit after a fixed prior retained charge. Every
// harness below over the arbitrary local ledger ran CBMC out of memory, so
// they list concrete ledger states: one that admits every step and one that
// refuses the step under test.
fn fixed(limit: usize, prior: usize) -> MemoryBudget {
    let ledger = MemoryBudget::new(limit);
    if let Ok(r) = ledger.reserve(prior) {
        r.commit().retain();
    }
    ledger
}

// The ring of 3 u64 (24 bytes) fits both states; growing it needs 24 bytes held
// plus the new request (40 or 48 bytes), refused at limit 40.
#[kani::proof]
#[kani::unwind(5)]
fn deque_grow_unwrapped_fixed() {
    grow(&fixed(256, 0), false, false);
    grow(&fixed(40, 0), false, false);
    grow(&fixed(256, 0), false, true);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_grow_wrapped_fixed() {
    grow(&fixed(256, 0), true, false);
    grow(&fixed(40, 0), true, false);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_grow_wrapped_exact_fixed() {
    grow(&fixed(256, 0), true, true);
    grow(&fixed(40, 0), true, true);
}

// Shrinking 3 to 2 slots: 24 bytes held plus the 16-byte request, refused at
// limit 30 (a moved ring is then restored).
#[kani::proof]
#[kani::unwind(5)]
fn deque_shrink_fixed() {
    shrink(&fixed(256, 0), false, true);
    shrink(&fixed(256, 0), false, false);
    shrink(&fixed(30, 0), false, true);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_shrink_wrapped_fixed() {
    shrink(&fixed(256, 0), true, true);
    shrink(&fixed(30, 0), true, true);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_shrink_wrapped_back_fixed() {
    shrink(&fixed(256, 0), true, false);
    shrink(&fixed(30, 0), true, false);
}

// u64: the owner holds 32 bytes (growth minimum 4), the copy 8 (refused at 36).
#[kani::proof]
#[kani::unwind(5)]
fn deque_try_clone_fixed() {
    let copied = clone::<u64>(&fixed(256, 0), kani::any());
    kani::cover!(copied, "cloned");
    let copied = clone::<u64>(&fixed(36, 0), kani::any());
    kani::cover!(!copied, "refused");
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_vec_round_trip_fixed() {
    vec_round_trip::<()>(&fixed(256, 0), false);
    vec_round_trip::<u64>(&fixed(256, 0), false);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_vec_round_trip_wrapped_fixed() {
    vec_round_trip::<u64>(&fixed(256, 0), true);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_try_from_std_in_local() {
    let ledger = local();
    from_std::<(), _>(Budget::Limited(&ledger), Accounting::Local(&ledger), true);
    let ledger = local();
    from_std::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger), false);
    let ledger = local();
    from_std::<u64, _>(Budget::Limited(&ledger), Accounting::Local(&ledger), true);
}

#[kani::proof]
#[kani::unwind(5)]
fn deque_try_from_std_in_owned() {
    if let Ok(policy) = OwnedBudget::try_new(kani::any()) {
        if let Ok(r) = policy.reserve(kani::any()) {
            r.commit().retain();
        }
        if let Ok(probe) = policy.try_clone() {
            kani::cover!(true, "owned policy");
            from_std::<u64, _>(policy, probe.budget(), true);
        }
    }
}

// The exchange of try_clone_from (`mem::swap(self, &mut replacement)`), reached
// only for an element type without a copy witness. That type's clone path
// (clone_to: into_vec, Vec::try_extend_cloned, from_vec) ran CBMC out of memory
// with the product loop contracts, so this harness exists only in the build
// without `jzap_loop_contracts`: its loops are unrolled, unwinding assertions
// stay on, unwind 8 (the swap of a whole owner needs 7). It runs in its own Kani
// invocation (scripts/charge_closure.py UNROLLED_HARNESSES). Token is one byte
// with a TryClone and no copy witness: the ring's growth minimum is 8 bytes and
// the replacement holds exactly one.
#[cfg(not(jzap_loop_contracts))]
#[derive(Debug)]
struct Token(u8);

#[cfg(not(jzap_loop_contracts))]
impl crate::TryClone for Token {
    fn try_clone(&self) -> Result<Self, Error> {
        Ok(Token(self.0))
    }
}

#[cfg(not(jzap_loop_contracts))]
fn tokens(budget: &MemoryBudget, len: usize) -> VecDeque<Token, Budget<'_>> {
    let mut owner = VecDeque::<Token, _>::new_in(Budget::Limited(budget));
    if len == 1 {
        let _ = owner.try_push_back(Token(kani::any()));
    }
    owner
}

// try_clone_from of a ring of `source` values into a ring of `target` values:
// the source's charge stays beside the target's; on success the target holds
// the replacement's charge (the exchanged-out storage released), on refusal its
// own. Returns whether the exchange happened.
#[cfg(not(jzap_loop_contracts))]
fn exchange(budget: &MemoryBudget, target: usize, source: usize) -> bool {
    let ledger = Accounting::Local(budget);
    let before = committed(ledger);
    let mut owner = tokens(budget, target);
    charged(&owner, ledger, before);
    let middle = committed(ledger);
    let values = tokens(budget, source);
    charged(&values, ledger, middle);
    let held = before + values.cap.layout().size();
    charged(&owner, ledger, held);
    let exchanged = match crate::TryClone::try_clone_from(&mut owner, &values) {
        Ok(()) => {
            assert!(owner.len() == values.len());
            charged(&owner, ledger, held);
            true
        }
        Err(_) => {
            assert!(owner.len() == target);
            charged(&owner, ledger, held);
            false
        }
    };
    drop(values);
    charged(&owner, ledger, before);
    drop(owner);
    assert!(committed(ledger) == before);
    exchanged
}

// Lengths (1, 1): both rings hold 8 bytes and the replacement 1, refused at
// limit 16. Lengths (0, 1): the empty ring holds nothing, refused at limit 8.
#[cfg(not(jzap_loop_contracts))]
#[kani::proof]
#[kani::unwind(8)]
fn deque_try_clone_from_exchange_fixed() {
    let exchanged = exchange(&fixed(256, 0), 1, 1);
    kani::cover!(exchanged, "exchanged (1, 1)");
    let exchanged = exchange(&fixed(16, 0), 1, 1);
    kani::cover!(!exchanged, "refused (1, 1)");
    let exchanged = exchange(&fixed(256, 0), 0, 1);
    kani::cover!(exchanged, "exchanged (0, 1)");
    let exchanged = exchange(&fixed(8, 0), 0, 1);
    kani::cover!(!exchanged, "refused (0, 1)");
}
