//! The one ledger word of `ConcurrentMemoryBudget`. In every build this is
//! exactly an `AtomicUsize` (the loom type under `jzap_loom`): `new`, `load`,
//! `compare_exchange` and `fetch_sub` forward to it with `Ordering::Relaxed`,
//! and `Debug` prints the inner atomic. It is a crate type so that the
//! verification build can attach the ghost ledger to the three operations.
//!
//! This wrapper is the single trusted projection of the concurrent ledger
//! (basis `relaxed-projection`, approved by the owner on 2026-11-30,
//! docs/premise-proofs.md): each `compare_exchange` and `fetch_sub` on this one
//! location is an atomic read-modify-write that reads its immediate
//! predecessor in the location's modification order, which holds for every
//! ordering; `load` is specified with no relation to the ghost state. Its text
//! is pinned by scripts/ledger_atomic_spec.py.
use core::fmt;
#[cfg(all(not(verus_keep_ghost), not(jzap_loom)))]
use core::sync::atomic::{AtomicUsize, Ordering};
#[cfg(all(not(verus_keep_ghost), jzap_loom))]
use loom::sync::atomic::{AtomicUsize, Ordering};

#[cfg(not(verus_keep_ghost))]
#[repr(transparent)]
pub(super) struct LedgerAtomic(AtomicUsize);
#[cfg(not(verus_keep_ghost))]
impl LedgerAtomic {
    #[cfg(not(jzap_loom))]
    #[inline]
    pub(super) const fn new(value: usize) -> Self {
        Self(AtomicUsize::new(value))
    }
    #[cfg(jzap_loom)]
    #[inline]
    pub(super) fn new(value: usize) -> Self {
        Self(AtomicUsize::new(value))
    }
    #[inline]
    pub(super) fn load(&self) -> usize {
        self.0.load(Ordering::Relaxed)
    }
    #[inline]
    pub(super) fn compare_exchange(&self, current: usize, new: usize) -> Result<usize, usize> {
        self.0
            .compare_exchange(current, new, Ordering::Relaxed, Ordering::Relaxed)
    }
    #[inline]
    pub(super) fn fetch_sub(&self, value: usize) -> usize {
        self.0.fetch_sub(value, Ordering::Relaxed)
    }
}
#[cfg(not(verus_keep_ghost))]
impl fmt::Debug for LedgerAtomic {
    #[inline]
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        fmt::Debug::fmt(&self.0, f)
    }
}

// Verification build only (`verus_keep_ghost`, rule F): the same operations over
// a vstd `PAtomicUsize` whose permission lives in an `AtomicInvariant` together
// with the ghost authority of the live tokens (one entry per live reservation
// or charge). The invariant is the concurrent ledger predicate: the word is the
// sum of the live tokens and at most the limit. vstd models each operation as
// one atomic step; that this stands for the `Relaxed` operations above is the
// approved trusted fact (basis `relaxed-projection`). `load` has no
// postcondition: its result is related to no ghost state.
#[cfg(verus_keep_ghost)]
use crate::budget::ledger_ghost::{Token, sum, sum_insert, sum_remove};
#[cfg(verus_keep_ghost)]
use vstd::atomic::{PAtomicUsize, PermissionUsize};
#[cfg(verus_keep_ghost)]
use vstd::invariant::{AtomicInvariant, InvariantPredicate};
#[cfg(verus_keep_ghost)]
use vstd::open_atomic_invariant;
#[cfg(verus_keep_ghost)]
use vstd::prelude::*;
#[cfg(verus_keep_ghost)]
use vstd::resource::Loc;
#[cfg(verus_keep_ghost)]
use vstd::resource::map::GhostMapAuth;
#[cfg(verus_keep_ghost)]
verus! {
/// The constant of the ledger invariant: the limit, the atomic and the token authority.
pub ghost struct LedgerKey {
    pub limit: usize,
    pub atomic: int,
    pub tokens: Loc,
}
/// The state inside the invariant: the word's permission and the token authority.
pub tracked struct LedgerWord {
    pub tracked perm: PermissionUsize,
    pub tracked tokens: GhostMapAuth<nat, usize>,
    pub ghost next: nat,
}
pub struct LedgerPredicate;
impl InvariantPredicate<LedgerKey, LedgerWord> for LedgerPredicate {
    /// The concurrent ledger predicate: `used` is the sum of the live tokens
    /// (reservations and charges) and at most the limit.
    open spec fn inv(k: LedgerKey, s: LedgerWord) -> bool {
        s.perm.view().patomic == k.atomic && s.tokens.id() == k.tokens
        && s.tokens@.dom().finite()
        && (forall|i: nat| s.tokens@.contains_key(i) ==> i < s.next)
        && s.perm.view().value as nat == sum(s.tokens@)
        && s.perm.view().value <= k.limit
    }
}
pub open spec fn ledger_namespace() -> int { 0x6a7a6170 }
pub(super) struct LedgerAtomic {
    atomic: PAtomicUsize,
    invariant: Tracked<AtomicInvariant<LedgerKey, LedgerWord, LedgerPredicate>>,
}
impl LedgerAtomic {
    pub(crate) closed spec fn wf(&self) -> bool {
        self.invariant@.constant().atomic == self.atomic.id()
            && self.invariant@.namespace() == ledger_namespace()
    }
    pub(crate) closed spec fn limit(&self) -> usize { self.invariant@.constant().limit }
    /// A live token of exactly `bytes` in this ledger.
    pub(crate) closed spec fn token(&self, t: Token, bytes: usize) -> bool {
        t.id() == self.invariant@.constant().tokens && t.value() == bytes
    }
    pub(super) const fn new(value: usize, limit: usize) -> (r: Self)
        requires value == 0,
        ensures r.wf(), r.limit() == limit,
    {
        let (atomic, Tracked(perm)) = PAtomicUsize::new(value);
        let tracked (tokens, _empty) = GhostMapAuth::<nat, usize>::new(Map::empty());
        let ghost key = LedgerKey { limit, atomic: atomic.id(), tokens: tokens.id() };
        let tracked invariant = AtomicInvariant::new(key, LedgerWord { perm, tokens, next: 0 }, ledger_namespace());
        LedgerAtomic { atomic, invariant: Tracked(invariant) }
    }
    pub(super) fn load(&self) -> usize
        requires self.wf(),
    {
        let r;
        open_atomic_invariant!(self.invariant.borrow() => s => {
            r = self.atomic.load(Tracked(&s.perm));
        });
        r
    }
    pub(super) fn compare_exchange(&self, current: usize, new: usize, token: &mut Tracked<Option<Token>>) -> (r: Result<usize, usize>)
        requires self.wf(), current <= new, new <= self.limit(), old(token)@.is_none(),
        ensures match r {
            Ok(v) => v == current && final(token)@.is_some()
                && self.token(final(token)@.unwrap(), (new - current) as usize),
            Err(_) => final(token)@.is_none(),
        },
    {
        let r;
        open_atomic_invariant!(self.invariant.borrow() => s => {
            r = self.atomic.compare_exchange(Tracked(&mut s.perm), current, new);
            proof {
                if r is Ok {
                    let bytes = (new - current) as usize;
                    sum_insert(s.tokens@, s.next, bytes);
                    let tracked t = s.tokens.insert(s.next, bytes);
                    s.next = s.next + 1;
                    *token.borrow_mut() = Some(t);
                }
            }
        });
        r
    }
    pub(super) fn fetch_sub(&self, value: usize, token: Tracked<Token>) -> usize
        requires self.wf(), self.token(token@, value),
    {
        let r;
        let tracked t = token.get();
        open_atomic_invariant!(self.invariant.borrow() => s => {
            proof {
                t.agree(&s.tokens);
                sum_remove(s.tokens@, t.key());
            }
            r = self.atomic.fetch_sub(Tracked(&mut s.perm), value);
            proof { s.tokens.delete_points_to(t); }
        });
        r
    }
}
}
#[cfg(verus_keep_ghost)]
impl fmt::Debug for LedgerAtomic {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("LedgerAtomic")
    }
}
