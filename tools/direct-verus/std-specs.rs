//! Verus specifications for Rust 1.95 core and alloc items that vstd does not
//! specify.
//!
//! Like vstd's own `std_specs`, each entry is an `assume_specification`: the
//! verifier trusts it as the documented behaviour of the pinned core function.
//! The product crate is verified with `--no-cheating`, which rejects such
//! entries inside it, so they live in this separate crate and are imported.
//! `scripts/verus_std_specs.py` checks every entry against the installed
//! Rust 1.95 core and alloc source before building this crate.
// `NonNull<T>` is declared with `T: PointeeSized`; an external type
// specification must repeat the bound.
#![feature(sized_hierarchy)]
extern crate alloc;
use vstd::prelude::*;

verus! {

// library/core/src/hint.rs, `select_unpredictable`: "This method is
// functionally equivalent to `fn select_unpredictable<T>(b: bool, true_val:
// T, false_val: T) -> T { if b { true_val } else { false_val } }` but might
// generate different assembly."
pub assume_specification<T>[ core::hint::select_unpredictable::<T> ](
    condition: bool,
    true_val: T,
    false_val: T,
) -> (r: T)
    ensures
        r == if condition { true_val } else { false_val },
;

// library/core/src/mem/mod.rs, `forget`: "Takes ownership and "forgets"
// about the value **without running its destructor**." The specification
// states nothing beyond termination: the value is consumed (moved) and no
// postcondition is given. Approved by the owner on 2026-11-30 (docs/premise-proofs.md,
// unit 2).
pub assume_specification<T>[ core::mem::forget::<T> ](t: T);

// library/core/src/alloc/layout.rs, `Layout`: "Layout of a block of memory."
// Opaque: no field or invariant of the type is stated. Approved by the owner
// on 2026-11-30 (docs/premise-proofs.md, unit 2, storage::deallocate).
#[verifier::external_type_specification]
#[verifier::external_body]
pub struct ExLayout(core::alloc::Layout);

// library/core/src/ptr/non_null.rs, `NonNull<T>`: "`*mut T` but non-zero and
// [covariant]." Opaque: neither non-nullness nor any other property of the
// pointer is stated. Approved by the owner on 2026-11-30 (docs/premise-proofs.md,
// unit 2, storage::deallocate).
#[verifier::external_type_specification]
#[verifier::external_body]
#[verifier::reject_recursive_types(T)]
pub struct ExNonNull<T: core::marker::PointeeSized>(core::ptr::NonNull<T>);

// The size of a layout value, as `Layout::size` returns it. Uninterpreted:
// nothing about the value is stated, only that `size` is a function of the
// layout (it is a `const fn` of `&self`).
pub uninterp spec fn layout_size(layout: core::alloc::Layout) -> usize;

// library/core/src/alloc/layout.rs, `Layout::size`: "The minimum size in bytes
// for a memory block of this layout." The specification states only that the
// result is `layout_size` of the layout, so two calls on one layout agree.
// Approved by the owner on 2026-11-30 (docs/premise-proofs.md, unit 2,
// storage::deallocate).
pub assume_specification[ core::alloc::Layout::size ](layout: &core::alloc::Layout) -> (r: usize)
    ensures
        r == layout_size(*layout),
;

// library/core/src/ptr/non_null.rs, `NonNull::as_ptr`: "Acquires the
// underlying `*mut` pointer." No postcondition: nothing is stated about the
// returned pointer. Approved by the owner on 2026-11-30 (docs/premise-proofs.md,
// unit 2, storage::deallocate).
pub assume_specification<T: core::marker::PointeeSized>[ core::ptr::NonNull::<T>::as_ptr ](p: core::ptr::NonNull<T>) -> *mut T;

// library/alloc/src/alloc.rs, `dealloc`: "Deallocates memory with the global
// allocator." No precondition and no postcondition: Verus does not model the
// allocation, so the documented safety contract (see `GlobalAlloc::dealloc`:
// the block was allocated by this allocator with this layout) is not checked
// by Verus; it stays the Rust `unsafe` contract of the caller. Approved by the
// owner on 2026-11-30 (docs/premise-proofs.md, unit 2, storage::deallocate).
pub assume_specification[ alloc::alloc::dealloc ](ptr: *mut u8, layout: core::alloc::Layout);

} // verus!
