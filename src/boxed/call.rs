//! Explicit consuming callable adaptation without an arity limit or allocation.
use super::*;
#[doc(hidden)]
pub use alloc::boxed::Box as StandardCallOwner;
#[doc(hidden)]
pub struct CallRelease<P: AllocationPolicy> {
    policy: P,
    bytes: usize,
}
/// Split an owner into the charge release and the standard owner of its allocation.
/// No allocation is performed. The release owns the charge of the allocation;
/// dropping it ends jzap's accounting for that allocation, as `Vec::into_std` does.
/// `box_call_once!` drops it after the standard owning call frees the storage.
#[doc(hidden)]
pub fn into_call_parts<T: ?Sized, P: AllocationPolicy>(
    this: Box<T, P>,
) -> (CallRelease<P>, StandardCallOwner<T>) {
    let bytes = Box::allocation_layout(&this).size();
    let (ptr, policy) = Box::into_raw_parts(this);
    let release = CallRelease { policy, bytes };
    // SAFETY: identical global allocation layout; ownership transferred once.
    // The charge moves to the release; the std owner frees without accounting.
    let owner = unsafe { alloc::boxed::Box::from_raw(ptr.as_ptr()) };
    (release, owner)
}
impl<P: AllocationPolicy> Drop for CallRelease<P> {
    fn drop(&mut self) {
        self.policy.budget().release(
            self.bytes,
            #[cfg(verus_keep_ghost)]
            &mut vstd::prelude::Tracked::assume_new(),
            #[cfg(verus_keep_ghost)]
            vstd::prelude::Tracked::assume_new(),
        );
    }
}
/// Consume a boxed callable with arbitrary arguments, including dyn FnOnce.
/// No allocation is performed. Budget accounting is retained through the call
/// and released after the standard owning-call implementation frees its storage.
#[macro_export]
macro_rules! box_call_once {
    (@argument_type $arg:expr) => { _ };
    ($value:expr; $($arg:expr),* $(,)?) => {{
        // The release is declared before the callable, so local destruction order
        // frees the standard callable owner before releasing its charge.
        let (__release, __owner) = $crate::boxed::into_call_parts($value);
        // Explicit FnOnce selection also works around concrete Box call inference
        // selecting Fn on supported stable Rust. Coercion preserves the allocation.
        let __callable: $crate::boxed::StandardCallOwner<dyn FnOnce($($crate::box_call_once!(@argument_type $arg)),*) -> _ + '_> =
            __owner;
        __callable($($arg),*)
    }};
}
