//! Borrowed ledgers and explicit fallible ownership of allocation budgets.
use crate::Error;
use crate::budget_numeric;
mod ledger_cell;
use ledger_cell::LedgerCell;
#[cfg(all(kani, jzap_loop_contracts))]
#[path = "budget_proofs.rs"]
mod panic_proofs;
#[derive(Debug)]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct MemoryBudget {
    limit: usize,
    occupied: LedgerCell,
    available: LedgerCell,
}
#[cfg_attr(verus_keep_ghost, verus_verify)]
impl MemoryBudget {
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires old(opening)@.empty(),
        ensures r.fresh(final(opening)@), r.spec_limit() == limit,
    ))]
    pub const fn new(
        limit: usize,
        #[cfg(verus_keep_ghost)] opening: &mut Tracked<LedgerOpening>,
    ) -> Self {
        Self {
            limit,
            occupied: LedgerCell::new(
                0,
                #[cfg(verus_keep_ghost)]
                opening,
            ),
            available: LedgerCell::new(
                limit,
                #[cfg(verus_keep_ghost)]
                opening,
            ),
        }
    }
    pub const fn limit(&self) -> usize {
        self.limit
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(g@),
        ensures r as nat == g@.charged_sum(),
    ))]
    pub fn occupied(&self, #[cfg(verus_keep_ghost)] g: &Tracked<LedgerGhost>) -> usize {
        unsafe {
            self.occupied.get(
                #[cfg(verus_keep_ghost)]
                g,
            )
        }
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(g@),
        ensures r as nat == g@.reserved_sum(),
    ))]
    pub fn reserved(&self, #[cfg(verus_keep_ghost)] g: &Tracked<LedgerGhost>) -> usize {
        // Invariant: occupied + available <= limit; the rest is reserved.
        let available = unsafe {
            self.available.get(
                #[cfg(verus_keep_ghost)]
                g,
            )
        };
        budget_numeric::pending(
            self.limit,
            unsafe {
                self.occupied.get(
                    #[cfg(verus_keep_ghost)]
                    g,
                )
            },
            available,
        )
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(g@),
        ensures r == g@.available_value(),
    ))]
    pub fn available(&self, #[cfg(verus_keep_ghost)] g: &Tracked<LedgerGhost>) -> usize {
        unsafe {
            self.available.get(
                #[cfg(verus_keep_ghost)]
                g,
            )
        }
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(old(g)@), old(token)@.is_none(),
        ensures self.wf(final(g)@), final(g)@.same_ledger(old(g)@),
            final(g)@.charged@ == old(g)@.charged@,
            match r {
                Ok(res) => bytes <= old(g)@.available_value() && res.of(self, bytes)
                    && final(token)@.is_some()
                    && final(g)@.pending_token(final(token)@.unwrap(), bytes)
                    && !old(g)@.pending@.contains_key(final(token)@.unwrap().key())
                    && !old(g)@.charged@.contains_key(final(token)@.unwrap().key())
                    && final(g)@.pending@ == old(g)@.pending@.insert(final(token)@.unwrap().key(), bytes)
                    && final(g)@.reserved_sum() == old(g)@.reserved_sum() + bytes as nat,
                Err(_) => bytes > old(g)@.available_value() && final(g)@ == old(g)@
                    && final(token)@.is_none(),
            },
    ))]
    pub fn reserve(
        &self,
        bytes: usize,
        #[cfg(verus_keep_ghost)] g: &mut Tracked<LedgerGhost>,
        #[cfg(verus_keep_ghost)] token: &mut Tracked<Option<Token>>,
    ) -> Result<Reservation<'_>, Error> {
        let available = budget_numeric::reserve(
            self.available(
                #[cfg(verus_keep_ghost)]
                g,
            ),
            bytes,
        )?;
        unsafe {
            self.available.set(
                available,
                #[cfg(verus_keep_ghost)]
                g,
            )
        };
        #[cfg(verus_keep_ghost)]
        proof! {
            let tracked t = g.borrow_mut().add_pending(bytes);
            *token.borrow_mut() = Some(t);
        }
        Ok(Reservation {
            budget: self,
            bytes,
        })
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(
        requires self.wf(old(g)@), old(g)@.charge_token(token@, bytes),
        ensures self.wf(final(g)@), final(g)@.same_ledger(old(g)@),
            final(g)@.pending@ == old(g)@.pending@,
            final(g)@.charged@ == old(g)@.charged@.remove(token@.key()),
            final(g)@.charged_sum() + bytes as nat == old(g)@.charged_sum(),
    ))]
    pub(crate) fn release(
        &self,
        bytes: usize,
        #[cfg(verus_keep_ghost)] g: &mut Tracked<LedgerGhost>,
        #[cfg(verus_keep_ghost)] token: Tracked<Token>,
    ) {
        #[cfg(verus_keep_ghost)]
        proof! {
            g.borrow().charge_bound(token.borrow(), bytes);
        }
        unsafe {
            self.occupied.set(
                budget_numeric::retire(
                    self.occupied.get(
                        #[cfg(verus_keep_ghost)]
                        g,
                    ),
                    bytes,
                ),
                #[cfg(verus_keep_ghost)]
                g,
            )
        };
        unsafe {
            self.available.set(
                budget_numeric::credit(
                    self.available.get(
                        #[cfg(verus_keep_ghost)]
                        g,
                    ),
                    bytes,
                ),
                #[cfg(verus_keep_ghost)]
                g,
            )
        };
        #[cfg(verus_keep_ghost)]
        proof! {
            g.borrow_mut().remove_charge(token.get(), bytes);
        }
    }
}
#[must_use]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct Reservation<'a> {
    budget: &'a MemoryBudget,
    bytes: usize,
}
impl<'a> Reservation<'a> {
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_verify)]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.held(old(g)@, token@), old(charge_token)@.is_none(),
        ensures self.spec_budget().wf(final(g)@), final(g)@.same_ledger(old(g)@),
            r.of(self.spec_budget(), self.spec_bytes()),
            final(charge_token)@.is_some(),
            final(g)@.charge_token(final(charge_token)@.unwrap(), self.spec_bytes()),
            final(charge_token)@.unwrap().key() == token@.key(),
            final(g)@.pending@ == old(g)@.pending@.remove(token@.key()),
            final(g)@.charged@ == old(g)@.charged@.insert(token@.key(), self.spec_bytes()),
            final(g)@.charged_sum() == old(g)@.charged_sum() + self.spec_bytes() as nat,
            final(g)@.reserved_sum() + self.spec_bytes() as nat == old(g)@.reserved_sum(),
    ))]
    pub fn commit(
        self,
        #[cfg(verus_keep_ghost)] g: &mut Tracked<LedgerGhost>,
        #[cfg(verus_keep_ghost)] token: Tracked<Token>,
        #[cfg(verus_keep_ghost)] charge_token: &mut Tracked<Option<Token>>,
    ) -> Charge<'a> {
        let bytes = self.bytes;
        #[cfg(verus_keep_ghost)]
        proof! {
            g.borrow().pending_bound(token.borrow(), bytes);
        }
        unsafe {
            self.budget.occupied.set(
                budget_numeric::credit(
                    self.budget.occupied.get(
                        #[cfg(verus_keep_ghost)]
                        g,
                    ),
                    bytes,
                ),
                #[cfg(verus_keep_ghost)]
                g,
            )
        };
        #[cfg(verus_keep_ghost)]
        proof! {
            let tracked t = g.borrow_mut().commit_pending(token.get(), bytes);
            *charge_token.borrow_mut() = Some(t);
        }
        let charge = Charge {
            budget: self.budget,
            bytes,
        };
        // The reservation becomes occupied without restoring available bytes.
        core::mem::forget(self);
        charge
    }
}
impl<'a> Drop for Reservation<'a> {
    #[inline]
    fn drop(&mut self) {
        unsafe {
            self.budget.available.set(
                budget_numeric::credit(
                    self.budget.available.get(
                        #[cfg(verus_keep_ghost)]
                        &Tracked::assume_new(),
                    ),
                    self.bytes,
                ),
                #[cfg(verus_keep_ghost)]
                &mut Tracked::assume_new(),
            )
        };
    }
}
#[must_use]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct Charge<'a> {
    budget: &'a MemoryBudget,
    bytes: usize,
}
impl<'a> Charge<'a> {
    #[cfg(feature = "alloc")]
    #[cfg_attr(verus_keep_ghost, verus_verify)]
    pub(crate) fn retain(self) {
        core::mem::forget(self);
    }
}
impl<'a> Drop for Charge<'a> {
    #[inline]
    fn drop(&mut self) {
        self.budget.release(
            self.bytes,
            #[cfg(verus_keep_ghost)]
            &mut Tracked::assume_new(),
            #[cfg(verus_keep_ghost)]
            Tracked::assume_new(),
        );
    }
}
// Verification build only: the ledger predicate, the token relations and the
// models of the two `Drop` bodies (docs/premise-proofs.md, unit 2, "Ledger
// proof with real ghost parameters"; the `Drop` bodies and their models are
// pinned by scripts/pinned_drop.py).
// Models of the two `Drop` bodies: with every `#[cfg(verus_keep_ghost)]`
// argument and `proof!` statement removed, each model body is its `Drop` body
// token for token (checked by scripts/pinned_drop.py). Only the ghost
// arguments differ: the model passes the caller's ghost ledger and token,
// the unverified `Drop` passes `Tracked::assume_new()`.
/// Budget choice is always explicit. Unmetered still reports allocator refusal.
#[derive(Clone, Copy, Debug)]
pub enum Budget<'a> {
    Limited(&'a MemoryBudget),
    Unmetered,
}

mod sealed {
    pub trait Sealed {}
    impl Sealed for super::Budget<'_> {}
    impl Sealed for super::Unmetered {}
    impl<P: super::AllocationPolicy> Sealed for &P {}
}
/// Sealed allocation policy: explicit duplication preserves the same accounting
/// domain without duplicating its charge. Refusal leaves the source unchanged.
pub trait AllocationPolicy: sealed::Sealed + crate::TryClone {
    fn budget(&self) -> Accounting<'_>;
}
/// A scoped policy borrow keeps the original owner alive without acquiring a
/// new policy owner. This is also used by infallible cleanup guards.
impl<P: AllocationPolicy> AllocationPolicy for &P {
    #[inline]
    fn budget(&self) -> Accounting<'_> {
        P::budget(self)
    }
}
impl AllocationPolicy for Budget<'_> {
    #[inline]
    fn budget(&self) -> Accounting<'_> {
        match *self {
            Budget::Limited(b) => Accounting::Local(b),
            Budget::Unmetered => Accounting::Unmetered,
        }
    }
}
impl crate::TryClone for Budget<'_> {
    #[inline]
    fn try_clone(&self) -> Result<Self, Error> {
        Ok(*self)
    }
}
/// Zero-sized explicit policy; an unmetered Box carries only its data pointer.
#[derive(Clone, Copy, Debug, Default)]
pub struct Unmetered;
impl crate::TryClone for Unmetered {
    #[inline]
    fn try_clone(&self) -> Result<Self, Error> {
        Ok(*self)
    }
}
impl AllocationPolicy for Unmetered {
    #[inline]
    fn budget(&self) -> Accounting<'_> {
        Accounting::Unmetered
    }
}

/// Ephemeral accounting dispatch. Stored policy handles keep their original size.
#[derive(Clone, Copy, Debug)]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub enum Accounting<'a> {
    Unmetered,
    Local(&'a MemoryBudget),
}
#[cfg(feature = "alloc")]
impl<'a> Accounting<'a> {
    /// Allocation ownership can move without a charge transfer only within the
    /// identical ledger. Equal limits or balances do not establish identity.
    #[inline]
    pub(crate) fn same_domain(self, other: Accounting<'_>) -> bool {
        match (self, other) {
            (Self::Unmetered, Accounting::Unmetered) => true,
            (Self::Local(a), Accounting::Local(b)) => core::ptr::eq(a, b),
            _ => false,
        }
    }
    #[inline]
    pub(crate) fn is_metered(self) -> bool {
        !matches!(self, Self::Unmetered)
    }
    #[inline]
    pub(crate) fn reserve(self, bytes: usize) -> Result<Option<AccountingReservation<'a>>, Error> {
        match self {
            Self::Unmetered => Ok(None),
            Self::Local(b) => b
                .reserve(
                    bytes,
                    #[cfg(verus_keep_ghost)]
                    &mut Tracked::assume_new(),
                    #[cfg(verus_keep_ghost)]
                    &mut Tracked::assume_new(),
                )
                .map(|r| Some(AccountingReservation::Local(r))),
        }
    }
    // Verification build: the caller hands over the charge token of exactly
    // `bytes` in the ledger this accounting names (local or concurrent).
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_verify)]
    #[cfg_attr(verus_keep_ghost, verus_spec(
        requires self.charged_by(old(g)@, token@, bytes),
    ))]
    pub(crate) fn release(
        self,
        bytes: usize,
        #[cfg(verus_keep_ghost)] g: &mut Tracked<LedgerGhost>,
        #[cfg(verus_keep_ghost)] token: Tracked<Token>,
    ) {
        match self {
            Self::Unmetered => {}
            Self::Local(b) => b.release(
                bytes,
                #[cfg(verus_keep_ghost)]
                g,
                #[cfg(verus_keep_ghost)]
                token,
            ),
        }
    }
}
#[cfg(feature = "alloc")]
pub(crate) enum AccountingReservation<'a> {
    Local(Reservation<'a>),
}
#[cfg(feature = "alloc")]
impl<'a> AccountingReservation<'a> {
    #[inline]
    pub(crate) fn commit(self) -> AccountingCharge<'a> {
        match self {
            Self::Local(r) => AccountingCharge::Local(r.commit(
                #[cfg(verus_keep_ghost)]
                &mut Tracked::assume_new(),
                #[cfg(verus_keep_ghost)]
                Tracked::assume_new(),
                #[cfg(verus_keep_ghost)]
                &mut Tracked::assume_new(),
            )),
        }
    }
}
#[cfg(feature = "alloc")]
pub(crate) enum AccountingCharge<'a> {
    Local(Charge<'a>),
}
#[cfg(feature = "alloc")]
impl AccountingCharge<'_> {
    #[inline]
    pub(crate) fn retain(self) {
        match self {
            Self::Local(c) => c.retain(),
        }
    }
}

#[cfg(all(test, feature = "alloc"))]
#[path = "../tests/support/policy_ownership.rs"]
mod policy_ownership_tests;
