//! Includes original product bodies, without extraction or rewriting.
#![feature(proc_macro_hygiene)]
#[path = "../../src/arithmetic/bounded.rs"]
pub mod bounded;
mod arithmetic { pub use crate::bounded; }
#[path = "../../src/error.rs"]
mod error;
pub use error::Error;
#[path = "../../src/slice/geometry.rs"]
mod geometry;
// Issue #16, unit 8, rule D (guarded-store; approved by the owner on
// 2026-11-29). The arithmetic of the store `guard.owner.len =
// Checked::new(next)` in `Scratch::try_resize_with_init`, on the product
// kernels: after the admission returned `Some`, and under the loop guard
// `index < new_len`, the stored value is `index + 1` and at most the capacity.
// The control flow that connects these facts to the store is checked by
// scripts/guarded_store.py.
#[cfg(verus_keep_ghost)]
use vstd::prelude::*;
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    requires index < new_len,
    ensures match out {
        Some(next) => next as int == index as int + 1 && next <= new_len && new_len <= cap,
        None => new_len > cap,
    },
))]
pub fn guarded_store_step(new_len: usize, cap: usize, index: usize) -> Option<usize> {
    match geometry::admitted_end(0, new_len, cap) {
        Some(_) => Some(geometry::initialized_next(index, new_len)),
        None => None,
    }
}
