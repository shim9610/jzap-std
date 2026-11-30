//! Root of the VeriFast subset crate for the local budget ledger (not a product file).
//! It declares only the product modules the ledger needs; both the original and the
//! verified subset crate use this root unchanged. See docs/verification/verifast.md.
#![no_std]
#![cfg_attr(not(jzap_vf_autotrait_probe), feature(negative_impls))]
pub mod arithmetic;
pub mod budget;
mod budget_numeric;
pub mod error;
pub use arithmetic::{
    ArithmeticError, Checked, DivisionError, DivisionError64, TryArithmetic, WrappingArithmetic,
};
pub use error::{Error, Rejected};

/// Stand-in for `crate::clone::TryClone` (src/clone.rs, outside the subset): the required
/// method only, and the `&T` impl that `AllocationPolicy for &P` needs.
pub trait TryClone: Sized {
    fn try_clone(&self) -> Result<Self, Error>;
}
impl<T: ?Sized> TryClone for &T {
    fn try_clone(&self) -> Result<Self, Error> {
        Ok(*self)
    }
}

// VeriFast 26.10 knows the std `Cell<T>` only as an opaque struct and takes it to be Sync
// when T is, so it would ask for a thread-independent share predicate of MemoryBudget. rustc
// already derives these three auto-trait facts; the negative impls state them for VeriFast.
// check.py compiles this root with `--cfg jzap_vf_autotrait_probe` on the stable product
// toolchain, without the impls, and the probe below fails to compile if any fact is false.
#[cfg(not(jzap_vf_autotrait_probe))]
impl !Sync for budget::MemoryBudget {}
#[cfg(not(jzap_vf_autotrait_probe))]
impl<'a> !Send for budget::Reservation<'a> {}
#[cfg(not(jzap_vf_autotrait_probe))]
impl<'a> !Send for budget::Charge<'a> {}

#[cfg(jzap_vf_autotrait_probe)]
mod autotrait_probe {
    // A call of `item` is ambiguous, and fails to compile, exactly when T implements the trait.
    pub trait AmbiguousIfSync<A> {
        fn item() {}
    }
    impl<T: ?Sized> AmbiguousIfSync<()> for T {}
    pub struct IsSync;
    impl<T: ?Sized + Sync> AmbiguousIfSync<IsSync> for T {}
    pub trait AmbiguousIfSend<A> {
        fn item() {}
    }
    impl<T: ?Sized> AmbiguousIfSend<()> for T {}
    pub struct IsSend;
    impl<T: ?Sized + Send> AmbiguousIfSend<IsSend> for T {}
    pub fn probe() {
        let _ = <crate::budget::MemoryBudget as AmbiguousIfSync<_>>::item;
        let _ = <crate::budget::Reservation<'static> as AmbiguousIfSend<_>>::item;
        let _ = <crate::budget::Charge<'static> as AmbiguousIfSend<_>>::item;
        // Negative control: Error is Sync, so this line must not compile.
        #[cfg(jzap_vf_autotrait_control)]
        let _ = <crate::error::Error as AmbiguousIfSync<_>>::item;
    }
}
