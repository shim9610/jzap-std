//! Kani harnesses of the heap `Drain` guard invariant on the product guard
//! (issue #16, group B; applied by precedent on 2026-12-10 on the conditions
//! of the VecDeque `Drain` decision `711ab1c`). The module is compiled only
//! under `cfg(kani)` and lives below `binary_heap::iter` because the guard
//! fields are private to that module.
use super::*;
use crate::collections::binary_heap::proofs::closure::{closure_exit, closure_heap};
use crate::vec::LengthLimit;
use ::core::mem;

/// The invariant of a heap `Drain` with the heap it borrows: the heap's Vec
/// has length 0 (the drained prefix is owned by the span), and the span lies
/// inside the capacity.
fn closure_drain_invariant<L: LengthPolicy>(drain: &Drain<'_, (), Unmetered, L>) -> bool {
    drain.heap.len() == 0
        && drain.span.front() <= drain.span.back()
        && drain.span.back() <= drain.heap.capacity()
}

/// An arbitrary guard over the given heap: every span that satisfies
/// `closure_drain_invariant`, and nothing else.
fn closure_drain<L: LengthPolicy>(
    heap: &mut BinaryHeap<(), Unmetered, L>,
) -> Drain<'_, (), Unmetered, L> {
    let span = Span::try_new(kani::any(), kani::any());
    kani::assume(span.is_ok());
    let Ok(span) = span else { unreachable!() };
    let drain = Drain { heap, span };
    kani::assume(closure_drain_invariant(&drain));
    drain
}

fn drain_constructor_case<L: LengthPolicy>(limit: L) {
    let mut heap = closure_heap(Unmetered, limit);
    let len = heap.len();
    let drain = heap.drain();
    assert!(closure_drain_invariant(&drain));
    assert!(drain.span.front() == 0 && drain.span.back() == len);
    kani::cover!(len > 1);
    mem::forget(drain);
}
/// `drain` (through `Drain::new`) establishes the guard invariant.
#[kani::proof]
fn drain_constructor_establishes_the_invariant() {
    drain_constructor_case(LengthLimit::new(kani::any()));
    drain_constructor_case(Unlimited);
}

fn drain_step_case<L: LengthPolicy>(limit: L) {
    let mut heap = closure_heap(Unmetered, limit);
    let cap = heap.capacity();
    let mut drain = closure_drain(&mut heap);
    let (front, back) = (drain.span.front(), drain.span.back());
    match kani::any::<u8>() {
        0 => {
            let taken = drain.next();
            assert!(taken.is_some() == (front < back));
            // The index read is the old front, below the old back.
            assert!(drain.span.back() == back);
            assert!(taken.is_none() || drain.span.front() == front + 1);
            kani::cover!(taken.is_some() && drain.span.front() < drain.span.back());
        }
        1 => {
            let taken = drain.next_back();
            assert!(taken.is_some() == (front < back));
            assert!(drain.span.front() == front);
            assert!(taken.is_none() || drain.span.back() == back - 1);
            kani::cover!(taken.is_some() && drain.span.front() < drain.span.back());
        }
        _ => {
            // `remaining` reads `span.len()` slots from `span.front()`, inside the capacity.
            let remaining = drain.remaining().len();
            assert!(remaining == back - front && front + remaining <= cap);
        }
    }
    assert!(closure_drain_invariant(&drain));
    assert!(drain.heap.capacity() == cap);
    mem::forget(drain);
}
/// `next`, `next_back` and `remaining` keep the guard invariant.
#[kani::proof]
fn drain_steps_preserve_the_invariant() {
    drain_step_case(LengthLimit::new(kani::any()));
    drain_step_case(Unlimited);
}

fn drain_drop_case<L: LengthPolicy>(limit: L) {
    let mut heap = closure_heap(Unmetered, limit);
    let (max, cap) = (heap.max_len(), heap.capacity());
    let drain = closure_drain(&mut heap);
    kani::cover!(drain.span.front() < drain.span.back());
    drop(drain);
    // `Drop for Drain` retires the remaining span and leaves the heap empty.
    assert!(heap.len() == 0 && heap.capacity() == cap);
    closure_exit(&heap, max);
}
/// `Drop for Drain`, from every guard state, leaves the heap empty under the
/// Vec invariant.
#[kani::proof]
fn drain_drop_restores_the_owner_invariant() {
    drain_drop_case(LengthLimit::new(kani::any()));
    drain_drop_case(Unlimited);
}
