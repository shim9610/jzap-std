//! Caller-owned concurrent accounting. `used` includes reservations and charges.
use super::admission::admit;
use crate::Error;
#[cfg(verus_keep_ghost)]
use crate::budget::ledger_ghost::Token;
mod ledger_atomic;
use ledger_atomic::LedgerAtomic;
#[cfg(verus_keep_ghost)]
use vstd::prelude::*;

#[derive(Debug)]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct ConcurrentMemoryBudget {
    limit: usize,
    used: LedgerAtomic,
}
#[cfg_attr(verus_keep_ghost, verus_verify)]
impl ConcurrentMemoryBudget {
    #[cfg(not(jzap_loom))]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        ensures r.wf(), r.spec_limit() == limit,
    ))]
    pub const fn new(limit: usize) -> Self {
        Self {
            limit,
            used: LedgerAtomic::new(
                0,
                #[cfg(verus_keep_ghost)]
                limit,
            ),
        }
    }
    #[cfg(jzap_loom)]
    pub fn new(limit: usize) -> Self {
        Self {
            limit,
            used: LedgerAtomic::new(0),
        }
    }
    pub const fn limit(&self) -> usize {
        self.limit
    }
    // The result is related to no ghost state (relaxed-projection: the load
    // of `used` has no postcondition).
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(
        requires self.wf(),
    ))]
    pub fn used(&self) -> usize {
        self.used.load()
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(
        requires self.wf(),
    ))]
    pub fn available(&self) -> usize {
        self.limit.saturating_sub(self.used())
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verifier::exec_allows_no_decreases_clause)]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(), old(token)@.is_none(),
        ensures match r {
            Ok(res) => res.of(self, bytes) && final(token)@.is_some()
                && self.token(final(token)@.unwrap(), bytes),
            Err(_) => final(token)@.is_none(),
        },
    ))]
    pub fn reserve(
        &self,
        bytes: usize,
        #[cfg(verus_keep_ghost)] token: &mut Tracked<Option<Token>>,
    ) -> Result<ConcurrentReservation<'_>, Error> {
        let mut used = self.used.load();
        #[cfg_attr(verus_keep_ghost, verus_spec(
            invariant self.wf(), token@.is_none(),
        ))]
        loop {
            let next = admit(self.limit, used, bytes)?;
            match self.used.compare_exchange(
                used,
                next,
                #[cfg(verus_keep_ghost)]
                token,
            ) {
                Ok(_) => {
                    return Ok(ConcurrentReservation {
                        budget: self,
                        bytes,
                    });
                }
                Err(observed) => used = observed,
            }
        }
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(
        requires self.wf(), self.token(token@, bytes),
    ))]
    pub(crate) fn release(&self, bytes: usize, #[cfg(verus_keep_ghost)] token: Tracked<Token>) {
        // Exactly one live reservation/charge owns these bytes: the token
        // (verification build) is in the ledger, so bytes <= current used.
        self.used.fetch_sub(
            bytes,
            #[cfg(verus_keep_ghost)]
            token,
        );
    }
}
#[must_use]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct ConcurrentReservation<'a> {
    budget: &'a ConcurrentMemoryBudget,
    bytes: usize,
}
impl<'a> ConcurrentReservation<'a> {
    pub fn bytes(&self) -> usize {
        self.bytes
    }
    // The reservation's token carries over to the charge unchanged: the
    // concurrent ledger counts reservations and charges in one word.
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_verify)]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        ensures r.of(self.spec_budget(), self.spec_bytes()),
    ))]
    pub fn commit(self) -> ConcurrentCharge<'a> {
        let charge = ConcurrentCharge {
            budget: self.budget,
            bytes: self.bytes,
        };
        core::mem::forget(self);
        charge
    }
}
impl Drop for ConcurrentReservation<'_> {
    #[inline]
    fn drop(&mut self) {
        self.budget.release(
            self.bytes,
            #[cfg(verus_keep_ghost)]
            Tracked::assume_new(),
        );
    }
}
#[must_use]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct ConcurrentCharge<'a> {
    budget: &'a ConcurrentMemoryBudget,
    bytes: usize,
}
impl ConcurrentCharge<'_> {
    pub fn bytes(&self) -> usize {
        self.bytes
    }
    #[cfg(feature = "alloc")]
    #[cfg_attr(verus_keep_ghost, verus_verify)]
    pub(crate) fn retain(self) {
        core::mem::forget(self);
    }
}
impl Drop for ConcurrentCharge<'_> {
    #[inline]
    fn drop(&mut self) {
        self.budget.release(
            self.bytes,
            #[cfg(verus_keep_ghost)]
            Tracked::assume_new(),
        );
    }
}
// Verification build only: the concurrent ledger predicate and the token
// relations (docs/premise-proofs.md, unit 2, "Concurrent ledger by a relaxed
// projection"). The ledger predicate itself is the invariant of the wrapper
// (`ledger_atomic::LedgerPredicate`): `used` is the sum of the live tokens and
// at most the limit, at every atomic step.
#[cfg(verus_keep_ghost)]
verus! {
impl ConcurrentMemoryBudget {
    pub closed spec fn spec_limit(&self) -> usize { self.limit }
    /// The wrapper's invariant is this budget's ledger, with this limit.
    pub closed spec fn wf(&self) -> bool {
        self.used.wf() && self.used.limit() == self.limit
    }
    /// A live token of exactly `bytes` in this ledger.
    pub closed spec fn token(&self, t: Token, bytes: usize) -> bool {
        self.used.token(t, bytes)
    }
}
impl<'a> ConcurrentReservation<'a> {
    pub closed spec fn spec_budget(&self) -> &'a ConcurrentMemoryBudget { self.budget }
    pub closed spec fn spec_bytes(&self) -> usize { self.bytes }
    pub open spec fn of(&self, budget: &ConcurrentMemoryBudget, bytes: usize) -> bool {
        self.spec_budget() == budget && self.spec_bytes() == bytes
    }
}
impl<'a> ConcurrentCharge<'a> {
    pub closed spec fn spec_budget(&self) -> &'a ConcurrentMemoryBudget { self.budget }
    pub closed spec fn spec_bytes(&self) -> usize { self.bytes }
    pub open spec fn of(&self, budget: &ConcurrentMemoryBudget, bytes: usize) -> bool {
        self.spec_budget() == budget && self.spec_bytes() == bytes
    }
}
}
// Models of the two `Drop` bodies: with every `#[cfg(verus_keep_ghost)]`
// argument removed, each model body is its `Drop` body token for token
// (checked by scripts/pinned_drop.py). The model passes the caller's token,
// the unverified `Drop` passes `Tracked::assume_new()`.
#[cfg(verus_keep_ghost)]
#[verus_verify]
impl ConcurrentReservation<'_> {
    #[verus_spec(
        requires old(self).spec_budget().wf(), old(self).spec_budget().token(token@, old(self).spec_bytes()),
    )]
    pub(crate) fn drop_model(&mut self, token: Tracked<Token>) {
        self.budget.release(
            self.bytes,
            #[cfg(verus_keep_ghost)]
            token,
        );
    }
}
#[cfg(verus_keep_ghost)]
#[verus_verify]
impl ConcurrentCharge<'_> {
    #[verus_spec(
        requires old(self).spec_budget().wf(), old(self).spec_budget().token(token@, old(self).spec_bytes()),
    )]
    pub(crate) fn drop_model(&mut self, token: Tracked<Token>) {
        self.budget.release(
            self.bytes,
            #[cfg(verus_keep_ghost)]
            token,
        );
    }
}
/// A one-word, thread-safe borrowed allocation policy.
#[derive(Clone, Copy, Debug)]
pub struct ConcurrentBudget<'a>(pub &'a ConcurrentMemoryBudget);
impl crate::TryClone for ConcurrentBudget<'_> {
    #[inline]
    fn try_clone(&self) -> Result<Self, Error> {
        Ok(*self)
    }
}

#[cfg(kani)]
mod proofs {
    use super::*;
    #[kani::proof]
    fn concurrent_budget_admission_all_machine_words() {
        let limit: usize = kani::any();
        let used: usize = kani::any();
        let bytes: usize = kani::any();
        let result = admit(limit, used, bytes);
        if used <= limit && bytes <= limit - used {
            let next = result.unwrap();
            assert!(next <= limit);
            assert_eq!(next as u128, used as u128 + bytes as u128);
        } else {
            assert!(result.is_err());
        }
    }
    #[kani::proof]
    #[kani::unwind(3)]
    fn actual_concurrent_reservation_commit_and_cancel() {
        let limit: usize = kani::any();
        let bytes: usize = kani::any();
        let budget = ConcurrentMemoryBudget::new(limit);
        if let Ok(token) = budget.reserve(bytes) {
            assert_eq!(budget.used(), bytes);
            if kani::any() {
                drop(token.commit());
            } else {
                drop(token);
            }
            assert_eq!(budget.used(), 0);
        } else {
            assert_eq!(budget.used(), 0);
        }
    }
}
