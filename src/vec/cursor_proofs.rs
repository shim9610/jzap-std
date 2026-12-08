//! Original nonallocating owner transitions over the complete numeric envelope.
use super::query_proofs::closure_owner;
use super::*;

// Issue #16 (owner decision of 2026-12-08): both harnesses are contracts of
// product rows. Each takes its owner from the pinned closure fixture
// `closure_owner` (any owner under the Vec invariant) and assumes nothing else.
fn push<L: LengthPolicy>(policy: L) {
    let mut owner = closure_owner::<(), _, _>(Unmetered, policy);
    let (length, capacity, limit) = (owner.len(), owner.capacity(), owner.max_len());
    let pointer = owner.as_slice().as_ptr();
    match owner.push_within_capacity(()) {
        Ok(place) => {
            assert!(length < capacity);
            assert!(core::ptr::eq(place, pointer));
        }
        Err(rejected) => {
            assert!(length == capacity && rejected.error == Error::Capacity);
            assert!(rejected.value == ());
        }
    }
    assert!(
        owner.len()
            == if length < capacity {
                length + 1
            } else {
                length
            }
    );
    assert!(owner.capacity() == capacity && owner.max_len() == limit);
    assert!(owner.as_slice().as_ptr() == pointer);
}

#[kani::proof]
fn within_capacity_push_preserves_every_numeric_owner() {
    push(LengthLimit::new(kani::any()));
    push(Unlimited);
}

#[kani::proof]
fn suffix_guard_restores_every_admitted_original_length() {
    // Every `original`: the guard truncates, so a word above the length leaves the owner as it is.
    let original: usize = kani::any();
    let mut owner = closure_owner::<(), _, _>(Unmetered, LengthLimit::new(kani::any()));
    let (initialized, capacity, limit) = (owner.len(), owner.capacity(), owner.max_len());
    let pointer = owner.as_slice().as_ptr();
    drop(SuffixGuard {
        owner: &mut owner,
        original,
    });
    assert!(owner.len() == original.min(initialized));
    assert!(owner.capacity() == capacity && owner.max_len() == limit);
    assert!(owner.as_slice().as_ptr() == pointer);
    kani::cover!(original < initialized);
}
