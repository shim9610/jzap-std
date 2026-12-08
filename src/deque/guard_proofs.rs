//! Kani harnesses of the `Drain` guard invariant on the product guard (issue #16,
//! unit 4; owner decision of 2026-12-08). The module is compiled only under
//! `cfg(kani)` and lives below `deque::iter` because the guard fields are
//! private to that module.
use super::*;
use crate::deque::proofs::closure::{closure_deque, closure_exit};

/// The invariant of a `Drain` guard with the owner it borrows: the owner's
/// length is `start`; the span lies inside the drained range `start..end`; the
/// range and the retained tail lie inside the capacity.
fn closure_guard_invariant<L: LengthPolicy>(drain: &Drain<'_, (), Unmetered, L>) -> bool {
    drain.owner.len() == drain.start
        && drain.start <= drain.span.front()
        && drain.span.front() <= drain.span.back()
        && drain.span.back() <= drain.end
        && drain
            .end
            .checked_add(drain.tail)
            .is_some_and(|length| length <= drain.owner.capacity())
}

/// An arbitrary guard over the given owner: every span, start, end and tail
/// word that satisfies `closure_guard_invariant`, and nothing else.
fn closure_guard<L: LengthPolicy>(
    owner: &mut VecDeque<(), Unmetered, L>,
) -> Drain<'_, (), Unmetered, L> {
    let span = Span::try_new(kani::any(), kani::any());
    kani::assume(span.is_ok());
    let Ok(span) = span else { unreachable!() };
    let drain = Drain {
        owner,
        span,
        start: kani::any(),
        end: kani::any(),
        tail: kani::any(),
    };
    kani::assume(closure_guard_invariant(&drain));
    drain
}

fn closure_bound() -> core::ops::Bound<usize> {
    match kani::any::<u8>() {
        0 => core::ops::Bound::Included(kani::any()),
        1 => core::ops::Bound::Excluded(kani::any()),
        _ => core::ops::Bound::Unbounded,
    }
}

fn guard_constructor_case<L: LengthPolicy>(limit: L) {
    let mut owner = closure_deque::<(), _, _>(Unmetered, limit);
    let len = owner.len();
    if let Ok(drain) = owner.drain((closure_bound(), closure_bound())) {
        assert!(closure_guard_invariant(&drain));
        assert!(drain.end.checked_add(drain.tail) == Some(len));
        kani::cover!(drain.start > 0 && drain.end > drain.start && drain.tail > 0);
        mem::forget(drain);
    }
}
/// The one constructor establishes the guard invariant.
#[kani::proof]
fn guard_constructor_establishes_the_invariant() {
    guard_constructor_case(LengthLimit::new(kani::any()));
    guard_constructor_case(Unlimited);
}

fn guard_step_case<L: LengthPolicy>(limit: L) {
    let mut owner = closure_deque::<(), _, _>(Unmetered, limit);
    let mut drain = closure_guard(&mut owner);
    let (front, back, end, tail) = (drain.span.front(), drain.span.back(), drain.end, drain.tail);
    if kani::any() {
        let taken = drain.next();
        assert!(taken.is_some() == (front < back));
        // The slot read by `next` is the old front of the span: inside the
        // drained range and below the length the drain started with.
        assert!(taken.is_none() || (front < end && front < end + tail));
        assert!(drain.span.back() == back);
        kani::cover!(taken.is_some() && drain.span.front() < drain.span.back());
    } else {
        let taken = drain.next_back();
        assert!(taken.is_some() == (front < back));
        assert!(taken.is_none() || (drain.span.back() < end && drain.span.back() < end + tail));
        assert!(drain.span.front() == front);
        kani::cover!(taken.is_some() && drain.span.front() < drain.span.back());
    }
    assert!(closure_guard_invariant(&drain));
    assert!(drain.end == end && drain.tail == tail);
    mem::forget(drain);
}
/// `next` and `next_back` preserve the guard invariant, and the slot they read
/// lies inside the drained range.
#[kani::proof]
fn guard_steps_preserve_the_invariant() {
    guard_step_case(LengthLimit::new(kani::any()));
    guard_step_case(Unlimited);
}

fn guard_drop_case<L: LengthPolicy>(limit: L) {
    let mut owner = closure_deque::<(), _, _>(Unmetered, limit);
    let max = owner.max_len();
    let drain = closure_guard(&mut owner);
    let (start, tail) = (drain.start, drain.tail);
    kani::cover!(start > 0 && tail > 0 && drain.end > start);
    drop(drain);
    // `Finish::drop` publishes the retained prefix and tail; the owner
    // invariant holds again.
    assert!(owner.len() == start + tail);
    closure_exit(&owner, max);
}
/// `Drop for Drain` (with its `Finish` guard), from every guard state, leaves
/// an owner under the owner invariant.
#[kani::proof]
#[kani::unwind(2)]
fn guard_drop_restores_the_owner_invariant() {
    guard_drop_case(LengthLimit::new(kani::any()));
    guard_drop_case(Unlimited);
}
