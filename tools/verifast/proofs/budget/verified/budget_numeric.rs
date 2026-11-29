//! Numeric transitions executed by the local Cell ledger.
use crate::Error;
use crate::arithmetic::bounded::{wrapping_add, wrapping_sub};
#[cfg(verus_keep_ghost)]
use vstd::prelude::*;

#[cfg_attr(verus_keep_ghost, verus_verify(dual_spec, open))]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    requires occupied as int + available as int <= limit,
    ensures out as int == limit as int - available as int - occupied as int,
))]
#[inline]
pub(crate) fn pending(limit: usize, occupied: usize, available: usize) -> usize
//@ req true;
//@ ens if occupied + available <= limit { result == limit - available - occupied } else { true };
//@ on_unwind_ens false;
{
    wrapping_sub(wrapping_sub(limit, available), occupied)
}

#[cfg_attr(verus_keep_ghost, verus_verify(dual_spec, open))]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    ensures match out {
        Ok(next) => bytes <= available && next as int == available as int - bytes as int,
        Err(Error::Budget { requested, available: left }) => requested == bytes
            && left == available && bytes > available,
        _ => false,
    },
))]
#[inline]
pub(crate) fn reserve(available: usize, bytes: usize) -> Result<usize, Error>
//@ req partial_thread_token(?t, ?m);
/*@ ens partial_thread_token(t, m) &*& match result {
        Result::Ok(next) => bytes <= available &*& next == available - bytes,
        Result::Err(e) => bytes > available &*& <error::Error>.own(t, e)
    }; @*/
//@ on_unwind_ens false;
/*@
safety_proof {
    open thread_token(_t);
    let outcome = call();
    close thread_token(_t);
    match outcome {
        returning(result) => {
            match result {
                Result::Ok(next) => { close usize_own(_t, next); }
                Result::Err(e) => {}
            }
            close <std::result::Result<usize, error::Error>>.own(_t, result);
        }
        unwinding => {}
    }
}
@*/
{
    if bytes > available {
        //@ close usize_own(t, bytes);
        //@ close usize_own(t, available);
        //@ close <error::Error>.own(t, error::Error::Budget(bytes, available));
        Err(Error::Budget {
            requested: bytes,
            available,
        })
    } else {
        Ok(wrapping_sub(available, bytes))
    }
}

#[cfg_attr(verus_keep_ghost, verus_verify(dual_spec, open))]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    requires current as int + bytes as int <= usize::MAX,
    ensures out as int == current as int + bytes as int,
))]
#[inline]
pub(crate) fn credit(current: usize, bytes: usize) -> usize
//@ req true;
//@ ens if current + bytes <= usize::MAX { result == current + bytes } else { true };
//@ on_unwind_ens false;
{
    wrapping_add(current, bytes)
}

#[cfg_attr(verus_keep_ghost, verus_verify(dual_spec, open))]
#[cfg_attr(verus_keep_ghost, verus_spec(out =>
    requires bytes <= current,
    ensures out as int == current as int - bytes as int,
))]
#[inline]
pub(crate) fn retire(current: usize, bytes: usize) -> usize
//@ req true;
//@ ens if bytes <= current { result == current - bytes } else { true };
//@ on_unwind_ens false;
{
    wrapping_sub(current, bytes)
}
