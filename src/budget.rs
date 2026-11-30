//! Borrowed ledgers and explicit fallible ownership of allocation budgets.
#[cfg(target_has_atomic = "ptr")]
pub(crate) mod admission;
#[cfg(feature = "alloc")]
mod owned;
#[cfg(feature = "alloc")]
pub use owned::OwnedBudget;
#[cfg(all(feature = "alloc", target_has_atomic = "ptr"))]
pub use owned::OwnedConcurrentBudget;
#[cfg(target_has_atomic = "ptr")]
mod concurrent;
use crate::Error;
use crate::budget_numeric;
#[cfg(target_has_atomic = "ptr")]
pub use concurrent::{
    ConcurrentBudget, ConcurrentCharge, ConcurrentMemoryBudget, ConcurrentReservation,
};
mod ledger_cell;
use ledger_cell::LedgerCell;
#[cfg(verus_keep_ghost)]
pub(crate) mod ledger_ghost;
#[cfg(verus_keep_ghost)]
use ledger_ghost::{LedgerGhost, LedgerOpening, Token};
#[cfg(verus_keep_ghost)]
use vstd::prelude::*;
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
        self.occupied.get(
            #[cfg(verus_keep_ghost)]
            g,
        )
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(g@),
        ensures r as nat == g@.reserved_sum(),
    ))]
    pub fn reserved(&self, #[cfg(verus_keep_ghost)] g: &Tracked<LedgerGhost>) -> usize {
        // Invariant: occupied + available <= limit; the rest is reserved.
        let available = self.available.get(
            #[cfg(verus_keep_ghost)]
            g,
        );
        budget_numeric::pending(
            self.limit,
            self.occupied.get(
                #[cfg(verus_keep_ghost)]
                g,
            ),
            available,
        )
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(g@),
        ensures r == g@.available_value(),
    ))]
    pub fn available(&self, #[cfg(verus_keep_ghost)] g: &Tracked<LedgerGhost>) -> usize {
        self.available.get(
            #[cfg(verus_keep_ghost)]
            g,
        )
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
        self.available.set(
            available,
            #[cfg(verus_keep_ghost)]
            g,
        );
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
        );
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
        );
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
        );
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
impl Drop for Reservation<'_> {
    #[inline]
    fn drop(&mut self) {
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
        );
    }
}
#[must_use]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct Charge<'a> {
    budget: &'a MemoryBudget,
    bytes: usize,
}
impl Charge<'_> {
    #[cfg(feature = "alloc")]
    #[cfg_attr(verus_keep_ghost, verus_verify)]
    pub(crate) fn retain(self) {
        core::mem::forget(self);
    }
}
impl Drop for Charge<'_> {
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
#[cfg(verus_keep_ghost)]
verus! {
impl MemoryBudget {
    pub closed spec fn spec_limit(&self) -> usize { self.limit }
    /// The ledger predicate: the permissions are those of the two words,
    /// `occupied` is the sum of the live charge tokens and
    /// `limit == occupied + available + (sum of the live reservation tokens)`,
    /// hence `occupied + available <= limit`.
    pub closed spec fn wf(&self, g: LedgerGhost) -> bool {
        g.occupied_id == self.occupied.id() && g.available_id == self.available.id()
        && g.ghost_wf()
        && self.limit as nat == g.occupied_value() as nat + g.available_value() as nat
            + g.reserved_sum()
    }
    /// The two permissions handed out by `new`.
    pub closed spec fn fresh(&self, o: LedgerOpening) -> bool {
        o.first.is_some() && o.second.is_some()
        && o.first.unwrap().id() == self.occupied.id() && *o.first.unwrap().value() == 0
        && o.second.unwrap().id() == self.available.id()
        && *o.second.unwrap().value() == self.limit
    }
    /// Opens the ghost ledger of a budget fresh from `new`.
    pub proof fn open_ledger(&self, tracked o: LedgerOpening) -> (tracked g: LedgerGhost)
        requires self.fresh(o),
        ensures self.wf(g), g.reserved_sum() == 0, g.charged_sum() == 0,
            g.available_value() == self.spec_limit(), g.occupied_value() == 0,
    {
        let tracked LedgerOpening { first, second } = o;
        let tracked mut occupied = first.tracked_unwrap();
        let tracked available = second.tracked_unwrap();
        occupied.is_exclusive(&available);
        LedgerGhost::open(occupied, available)
    }
    /// The balance stated by the ledger predicate.
    pub proof fn ledger_balance(&self, g: LedgerGhost)
        requires self.wf(g),
        ensures self.spec_limit() as nat
                == g.occupied_value() as nat + g.available_value() as nat + g.reserved_sum(),
            g.occupied_value() as nat == g.charged_sum(), g.ghost_wf(),
    {
    }
}
impl<'a> Reservation<'a> {
    pub closed spec fn spec_budget(&self) -> &'a MemoryBudget { self.budget }
    pub closed spec fn spec_bytes(&self) -> usize { self.bytes }
    /// This reservation is of `bytes` in `budget`.
    pub open spec fn of(&self, budget: &MemoryBudget, bytes: usize) -> bool {
        self.spec_budget() == budget && self.spec_bytes() == bytes
    }
    /// The ledger is well formed and `t` is this reservation's token.
    pub open spec fn held(&self, g: LedgerGhost, t: Token) -> bool {
        self.spec_budget().wf(g) && g.pending_token(t, self.spec_bytes())
    }
}
impl<'a> Accounting<'a> {
    /// `t` is a charge token of exactly `bytes` in the ledger this accounting
    /// names, and that ledger is well formed (`g` is the local ledger's ghost).
    pub open spec fn charged_by(&self, g: LedgerGhost, t: Token, bytes: usize) -> bool {
        match *self {
            Accounting::Unmetered => true,
            Accounting::Local(b) => b.wf(g) && g.charge_token(t, bytes),
            #[cfg(target_has_atomic = "ptr")]
            Accounting::Concurrent(b) => b.wf() && b.token(t, bytes),
        }
    }
}
impl<'a> Charge<'a> {
    pub closed spec fn spec_budget(&self) -> &'a MemoryBudget { self.budget }
    pub closed spec fn spec_bytes(&self) -> usize { self.bytes }
    pub open spec fn of(&self, budget: &MemoryBudget, bytes: usize) -> bool {
        self.spec_budget() == budget && self.spec_bytes() == bytes
    }
    /// The ledger is well formed and `t` is this charge's token.
    pub open spec fn held(&self, g: LedgerGhost, t: Token) -> bool {
        self.spec_budget().wf(g) && g.charge_token(t, self.spec_bytes())
    }
}
}
// Models of the two `Drop` bodies: with every `#[cfg(verus_keep_ghost)]`
// argument and `proof!` statement removed, each model body is its `Drop` body
// token for token (checked by scripts/pinned_drop.py). Only the ghost
// arguments differ: the model passes the caller's ghost ledger and token,
// the unverified `Drop` passes `Tracked::assume_new()`.
#[cfg(verus_keep_ghost)]
#[verus_verify]
impl Reservation<'_> {
    #[verus_spec(
        requires old(self).held(old(g)@, token@),
        ensures old(self).spec_budget().wf(final(g)@), final(g)@.same_ledger(old(g)@),
            final(g)@.charged@ == old(g)@.charged@,
            final(g)@.pending@ == old(g)@.pending@.remove(token@.key()),
            final(g)@.reserved_sum() + old(self).spec_bytes() as nat == old(g)@.reserved_sum(),
            final(g)@.available_value() as int
                == old(g)@.available_value() as int + old(self).spec_bytes() as int,
    )]
    pub(crate) fn drop_model(&mut self, g: &mut Tracked<LedgerGhost>, token: Tracked<Token>) {
        #[cfg(verus_keep_ghost)]
        proof! {
            g.borrow().pending_bound(token.borrow(), self.bytes);
        }
        self.budget.available.set(
            budget_numeric::credit(
                self.budget.available.get(
                    #[cfg(verus_keep_ghost)]
                    g,
                ),
                self.bytes,
            ),
            #[cfg(verus_keep_ghost)]
            g,
        );
        #[cfg(verus_keep_ghost)]
        proof! {
            g.borrow_mut().remove_pending(token.get(), self.bytes);
        }
    }
}
#[cfg(verus_keep_ghost)]
#[verus_verify]
impl Charge<'_> {
    #[verus_spec(
        requires old(self).held(old(g)@, token@),
        ensures old(self).spec_budget().wf(final(g)@), final(g)@.same_ledger(old(g)@),
            final(g)@.pending@ == old(g)@.pending@,
            final(g)@.charged@ == old(g)@.charged@.remove(token@.key()),
            final(g)@.charged_sum() + old(self).spec_bytes() as nat == old(g)@.charged_sum(),
    )]
    pub(crate) fn drop_model(&mut self, g: &mut Tracked<LedgerGhost>, token: Tracked<Token>) {
        self.budget.release(
            self.bytes,
            #[cfg(verus_keep_ghost)]
            g,
            #[cfg(verus_keep_ghost)]
            token,
        );
    }
}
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
    #[cfg(feature = "alloc")]
    impl Sealed for super::OwnedBudget {}
    #[cfg(all(feature = "alloc", target_has_atomic = "ptr"))]
    impl Sealed for super::OwnedConcurrentBudget {}
    impl<P: super::AllocationPolicy> Sealed for &P {}
    #[cfg(target_has_atomic = "ptr")]
    impl Sealed for super::ConcurrentBudget<'_> {}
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
    #[cfg(target_has_atomic = "ptr")]
    Concurrent(&'a ConcurrentMemoryBudget),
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
            #[cfg(target_has_atomic = "ptr")]
            (Self::Concurrent(a), Accounting::Concurrent(b)) => core::ptr::eq(a, b),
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
            #[cfg(target_has_atomic = "ptr")]
            Self::Concurrent(b) => b
                .reserve(
                    bytes,
                    #[cfg(verus_keep_ghost)]
                    &mut Tracked::assume_new(),
                )
                .map(|r| Some(AccountingReservation::Concurrent(r))),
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
            #[cfg(target_has_atomic = "ptr")]
            Self::Concurrent(b) => b.release(
                bytes,
                #[cfg(verus_keep_ghost)]
                token,
            ),
        }
    }
}
#[cfg(feature = "alloc")]
pub(crate) enum AccountingReservation<'a> {
    Local(Reservation<'a>),
    #[cfg(target_has_atomic = "ptr")]
    Concurrent(ConcurrentReservation<'a>),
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
            #[cfg(target_has_atomic = "ptr")]
            Self::Concurrent(r) => AccountingCharge::Concurrent(r.commit()),
        }
    }
}
#[cfg(feature = "alloc")]
pub(crate) enum AccountingCharge<'a> {
    Local(Charge<'a>),
    #[cfg(target_has_atomic = "ptr")]
    Concurrent(ConcurrentCharge<'a>),
}
#[cfg(feature = "alloc")]
impl AccountingCharge<'_> {
    #[inline]
    pub(crate) fn retain(self) {
        match self {
            Self::Local(c) => c.retain(),
            #[cfg(target_has_atomic = "ptr")]
            Self::Concurrent(c) => c.retain(),
        }
    }
}
#[cfg(target_has_atomic = "ptr")]
impl AllocationPolicy for ConcurrentBudget<'_> {
    #[inline]
    fn budget(&self) -> Accounting<'_> {
        Accounting::Concurrent(self.0)
    }
}

#[cfg(all(test, feature = "alloc"))]
#[path = "../tests/support/policy_ownership.rs"]
mod policy_ownership_tests;
