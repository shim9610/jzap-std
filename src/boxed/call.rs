//! Explicit consuming callable adaptation without an arity limit or allocation.
use super::*;
#[doc(hidden)]
pub use alloc::boxed::Box as StandardCallOwner;
#[doc(hidden)]
pub struct CallRelease<P: AllocationPolicy> {
    policy: P,
    bytes: usize,
}
/// Lend the standard owner of a Box allocation to `call`. No allocation is performed.
/// The charge release is a local declared before the call, so it drops after
/// `call` returns or unwinds, after a standard owning call has freed the storage.
/// A `call` that returns the standard owner ends jzap's accounting for that
/// allocation while it lives on, as `Vec::into_std` does. `box_call_once!` uses it.
#[doc(hidden)]
pub fn call_with<T: ?Sized, P: AllocationPolicy, R>(
    this: Box<T, P>,
    call: impl FnOnce(StandardCallOwner<T>) -> R,
) -> R {
    let bytes = Box::allocation_layout(&this).size();
    let (ptr, policy) = Box::into_raw_parts(this);
    let _release = CallRelease { policy, bytes };
    // SAFETY: identical global allocation layout; ownership transferred once.
    let owner = unsafe { alloc::boxed::Box::from_raw(ptr.as_ptr()) };
    call(owner)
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
///
/// `owner` is evaluated first, then the arguments from left to right in the
/// caller's scope (`?`, `return`, `break` and `.await` act there). Temporaries
/// created in argument expressions live until the macro's value is produced and
/// therefore drop after the charge has been released. Arguments are bound eight
/// per macro recursion step (names from separate expansions stay distinct), so
/// the calling crate's `recursion_limit` bounds the argument count: about 900 to
/// 1000 (942 measured with Rust 1.95.0) under the default limit of 128;
/// `#![recursion_limit = "..."]` raises it.
#[macro_export]
macro_rules! box_call_once {
    (@argument_type $arg:expr) => { _ };
    (@bind [$value:ident] [$($name:ident = $done:expr,)*] [] ) => {
        match ($($done,)*) {
            ($($name,)*) => $crate::boxed::call_with($value, move |__owner| {
                // Explicit FnOnce selection also works around concrete Box call inference
                // selecting Fn on supported stable Rust. Coercion preserves the allocation.
                let __callable: $crate::boxed::StandardCallOwner<dyn FnOnce($($crate::box_call_once!(@argument_type $done)),*) -> _ + '_> = __owner;
                __callable($($name),*)
            }),
        }
    };
    (@bind [$value:ident] [$($done:tt)*] [$a0:expr, $a1:expr, $a2:expr, $a3:expr, $a4:expr, $a5:expr, $a6:expr, $a7:expr $(, $rest:expr)*] ) => {
        $crate::box_call_once!(@bind [$value] [$($done)* __a0 = $a0, __a1 = $a1, __a2 = $a2, __a3 = $a3, __a4 = $a4, __a5 = $a5, __a6 = $a6, __a7 = $a7,] [$($rest),*])
    };
    (@bind [$value:ident] [$($done:tt)*] [$arg:expr $(, $rest:expr)*] ) => {
        $crate::box_call_once!(@bind [$value] [$($done)* __argument = $arg,] [$($rest),*])
    };
    ($value:expr; $($arg:expr),* $(,)?) => {{
        // The owner's temporaries drop here; the arguments are held by the match
        // below, and call_with drops its charge release after the callable.
        let __value = $value;
        $crate::box_call_once!(@bind [__value] [] [$($arg),*])
    }};
}
