//! Kani harnesses of the `PeekMut` guard invariant on the product guard (issue
//! #16, group B; applied by precedent on 2026-12-10 from the `Drain` guard of
//! VecDeque). The guard's fields are private to `collections::binary_heap`,
//! which this module is below, so no product file changes.
use super::*;
use crate::vec::LengthLimit;
use ::core::{mem, num::NonZeroUsize};
use closure::{closure_exit, closure_heap};

/// The invariant of a `PeekMut` guard with the heap it borrows: the heap is
/// nonempty; once the tail is hidden (`original_len` is `Some(n)`), the heap
/// holds only the root and `1 < n <= capacity`.
fn closure_peek_invariant<L: LengthPolicy>(guard: &PeekMut<'_, (), Unmetered, L>) -> bool {
    guard.heap.len() > 0
        && match guard.original_len {
            None => true,
            Some(n) => guard.heap.len() == 1 && n.get() > 1 && n.get() <= guard.heap.capacity(),
        }
}

/// An arbitrary guard over the given heap: every `original_len` word that
/// satisfies `closure_peek_invariant`, and nothing else.
fn closure_peek<L: LengthPolicy>(
    heap: &mut BinaryHeap<(), Unmetered, L>,
) -> PeekMut<'_, (), Unmetered, L> {
    let guard = PeekMut {
        heap,
        original_len: NonZeroUsize::new(kani::any()),
    };
    kani::assume(closure_peek_invariant(&guard));
    guard
}

fn peek_constructor_case<L: LengthPolicy>(limit: L) {
    let mut heap = closure_heap(Unmetered, limit);
    let len = heap.len();
    match heap.peek_mut() {
        Some(guard) => {
            assert!(closure_peek_invariant(&guard));
            assert!(guard.original_len.is_none() && guard.heap.len() == len);
            kani::cover!(len > 1);
            mem::forget(guard);
        }
        None => assert!(len == 0),
    }
}
/// `peek_mut` establishes the guard invariant.
#[kani::proof]
fn peek_constructor_establishes_the_invariant() {
    peek_constructor_case(LengthLimit::new(kani::any()));
    peek_constructor_case(Unlimited);
}

fn peek_step_case<L: LengthPolicy>(limit: L) {
    let mut heap = closure_heap(Unmetered, limit);
    let cap = heap.capacity();
    let mut guard = closure_peek(&mut heap);
    let (len, original) = (guard.heap.len(), guard.original_len);
    if kani::any() {
        let _root: &() = &guard;
        // `deref` changes nothing; the root it reads is below the length.
        assert!(guard.heap.len() == len && guard.original_len == original && 0 < guard.heap.len());
    } else {
        let _root: &mut () = &mut guard;
        // `deref_mut` hides the tail once; the root it returns is below the length.
        match original {
            Some(_) => assert!(guard.heap.len() == 1 && guard.original_len == original),
            None if len > 1 => {
                assert!(guard.heap.len() == 1 && guard.original_len.map(|n| n.get()) == Some(len))
            }
            None => assert!(guard.heap.len() == len && guard.original_len.is_none()),
        }
        kani::cover!(original.is_none() && len > 1);
    }
    assert!(closure_peek_invariant(&guard));
    assert!(guard.heap.capacity() == cap);
    mem::forget(guard);
}
/// `deref` and `deref_mut` preserve the guard invariant.
#[kani::proof]
fn peek_steps_preserve_the_invariant() {
    peek_step_case(LengthLimit::new(kani::any()));
    peek_step_case(Unlimited);
}

fn peek_end_case<L: LengthPolicy>(limit: L) {
    let mut heap = closure_heap(Unmetered, limit);
    let max = heap.max_len();
    let guard = closure_peek(&mut heap);
    let restored = match guard.original_len {
        Some(n) => n.get(),
        None => guard.heap.len(),
    };
    kani::cover!(guard.original_len.is_some());
    if kani::any() {
        drop(guard);
        // `Drop for PeekMut` restores the hidden length.
        assert!(heap.len() == restored);
    } else {
        let _value: () = PeekMut::pop(guard);
        // `PeekMut::pop` restores the hidden length, then removes one value.
        assert!(heap.len() == restored - 1);
    }
    closure_exit(&heap, max);
}
/// `Drop for PeekMut` and `PeekMut::pop`, from every guard state, leave a heap
/// under the Vec invariant with the restored length.
#[kani::proof]
#[kani::unwind(70)]
fn peek_end_restores_the_owner_invariant() {
    peek_end_case(LengthLimit::new(kani::any()));
    peek_end_case(Unlimited);
}
