//! Verification-only ghost state of the local ledger. The module is declared
//! under `cfg(verus_keep_ghost)` only, so no item of this file exists in any
//! other build (rule F, docs/premise-proofs.md).
//!
//! `LedgerGhost` holds the permissions of the two `LedgerCell` words (keyed by
//! cell identity) and two authoritative ghost maps: `pending` (one entry per
//! live `Reservation`) and `charged` (one entry per live charge, including
//! retained ones). A `Token` is a vstd `GhostPointsTo` of one entry; it can
//! only be obtained by an insert into the authority, so it stands for exactly
//! the bytes of one reservation or charge.
use vstd::cell::CellId;
use vstd::cell::pcell::PointsTo;
use vstd::prelude::*;
use vstd::resource::map::{GhostMapAuth, GhostPointsTo};

verus! {

pub type Token = GhostPointsTo<nat, usize>;

/// The permissions handed out by the two `LedgerCell::new` calls of
/// `MemoryBudget::new`, in field order.
pub tracked struct LedgerOpening {
    pub tracked first: Option<PointsTo<usize>>,
    pub tracked second: Option<PointsTo<usize>>,
}

impl LedgerOpening {
    pub open spec fn empty(self) -> bool {
        self.first.is_none() && self.second.is_none()
    }
    /// `self` is `old` with the permission of cell `id` holding `value` in
    /// its first free slot.
    pub open spec fn added(self, old: LedgerOpening, id: CellId, value: usize) -> bool {
        if old.first.is_none() {
            self.first.is_some() && self.first.unwrap().id() == id
                && *self.first.unwrap().value() == value && self.second == old.second
        } else {
            self.first == old.first && self.second.is_some() && self.second.unwrap().id() == id
                && *self.second.unwrap().value() == value
        }
    }
    pub proof fn add(tracked &mut self, tracked perm: PointsTo<usize>)
        requires old(self).second.is_none(),
        ensures final(self).added(*old(self), perm.id(), *perm.value()),
    {
        if self.first.is_none() {
            self.first = Some(perm);
        } else {
            self.second = Some(perm);
        }
    }
}

pub tracked struct LedgerGhost {
    pub tracked words: Map<CellId, PointsTo<usize>>,
    pub ghost occupied_id: CellId,
    pub ghost available_id: CellId,
    pub tracked pending: GhostMapAuth<nat, usize>,
    pub tracked charged: GhostMapAuth<nat, usize>,
    pub ghost next: nat,
}

pub open spec fn sum(m: Map<nat, usize>) -> nat
    decreases m.dom().len(),
{
    if m.dom().is_empty() {
        0
    } else {
        let key = choose|key: nat| m.dom().contains(key);
        m[key] as nat + sum(m.remove(key))
    }
}

pub proof fn sum_remove(m: Map<nat, usize>, key: nat)
    requires m.dom().finite(), m.dom().contains(key),
    ensures sum(m) == sum(m.remove(key)) + m[key] as nat,
    decreases m.dom().len(),
{
    let first = choose|k: nat| m.dom().contains(k);
    if first != key {
        sum_remove(m.remove(first), key);
        sum_remove(m.remove(key), first);
        assert(m.remove(first).remove(key) =~= m.remove(key).remove(first));
    }
}

pub proof fn sum_insert(m: Map<nat, usize>, key: nat, v: usize)
    requires m.dom().finite(), !m.dom().contains(key),
    ensures sum(m.insert(key, v)) == sum(m) + v as nat,
{
    assert(m.insert(key, v).remove(key) =~= m);
    sum_remove(m.insert(key, v), key);
}

pub proof fn sum_empty()
    ensures sum(Map::<nat, usize>::empty()) == 0,
{
}

impl LedgerGhost {
    /// The permission of cell `id` is held under its own identity.
    pub open spec fn word(self, id: CellId) -> bool {
        self.words.contains_key(id) && self.words[id].id() == id
    }
    pub open spec fn value_of(self, id: CellId) -> usize {
        *self.words[id].value()
    }
    /// `self` is `old` after a store of `value` to cell `id`.
    pub open spec fn updated(self, old: LedgerGhost, id: CellId, value: usize) -> bool {
        self.words == old.words.insert(id, self.words[id]) && self.word(id)
            && self.value_of(id) == value && self.occupied_id == old.occupied_id
            && self.available_id == old.available_id && self.pending == old.pending
            && self.charged == old.charged && self.next == old.next
    }
    /// The ghost part of the ledger predicate: two distinct words, finite
    /// maps with disjoint key sets, `next` above every key, and the value of
    /// `occupied` is the sum of the live charges.
    pub open spec fn ghost_wf(self) -> bool {
        self.word(self.occupied_id) && self.word(self.available_id)
        && self.occupied_id != self.available_id
        && self.pending@.dom().finite() && self.charged@.dom().finite()
        && self.pending@.dom().disjoint(self.charged@.dom())
        && (forall|k: nat| self.pending@.contains_key(k) ==> k < self.next)
        && (forall|k: nat| self.charged@.contains_key(k) ==> k < self.next)
        && self.occupied_value() as nat == sum(self.charged@)
    }
    pub open spec fn occupied_value(self) -> usize { self.value_of(self.occupied_id) }
    pub open spec fn available_value(self) -> usize { self.value_of(self.available_id) }
    pub open spec fn reserved_sum(self) -> nat { sum(self.pending@) }
    pub open spec fn charged_sum(self) -> nat { sum(self.charged@) }
    /// A reservation token of exactly `bytes` in this ledger.
    pub open spec fn pending_token(self, t: Token, bytes: usize) -> bool {
        t.id() == self.pending.id() && t.value() == bytes
    }
    /// A charge token of exactly `bytes` in this ledger.
    pub open spec fn charge_token(self, t: Token, bytes: usize) -> bool {
        t.id() == self.charged.id() && t.value() == bytes
    }
    /// Same authorities and cells: a token of `self` is a token of `other`.
    pub open spec fn same_ledger(self, other: LedgerGhost) -> bool {
        self.pending.id() == other.pending.id() && self.charged.id() == other.charged.id()
        && self.occupied_id == other.occupied_id && self.available_id == other.available_id
    }

    /// Builds the ghost ledger from the two cell permissions of a new budget.
    pub proof fn open(tracked occupied: PointsTo<usize>, tracked available: PointsTo<usize>)
        -> (tracked g: LedgerGhost)
        requires *occupied.value() == 0, occupied.id() != available.id(),
        ensures g.ghost_wf(), g.occupied_id == occupied.id(), g.available_id == available.id(),
            g.available_value() == *available.value(), g.occupied_value() == 0,
            g.pending@ == Map::<nat, usize>::empty(), g.charged@ == Map::<nat, usize>::empty(),
            g.reserved_sum() == 0, g.charged_sum() == 0,
    {
        let ghost occupied_id = occupied.id();
        let ghost available_id = available.id();
        let tracked mut words = Map::<CellId, PointsTo<usize>>::tracked_empty();
        words.tracked_insert(occupied_id, occupied);
        words.tracked_insert(available_id, available);
        let tracked (pending, _p) = GhostMapAuth::<nat, usize>::new(Map::empty());
        let tracked (charged, _c) = GhostMapAuth::<nat, usize>::new(Map::empty());
        sum_empty();
        LedgerGhost { words, occupied_id, available_id, pending, charged, next: 0 }
    }

    /// A live reservation token lies in `pending` and is bounded by its sum.
    pub proof fn pending_bound(tracked &self, tracked t: &Token, bytes: usize)
        requires self.ghost_wf(), self.pending_token(*t, bytes),
        ensures self.pending@.contains_key(t.key()), bytes as nat <= self.reserved_sum(),
    {
        t.agree(&self.pending);
        sum_remove(self.pending@, t.key());
    }

    /// A live charge token lies in `charged` and is bounded by `occupied`.
    pub proof fn charge_bound(tracked &self, tracked t: &Token, bytes: usize)
        requires self.ghost_wf(), self.charge_token(*t, bytes),
        ensures self.charged@.contains_key(t.key()), bytes as nat <= self.charged_sum(),
    {
        t.agree(&self.charged);
        sum_remove(self.charged@, t.key());
    }

    /// Records a new reservation of `bytes` and returns its token.
    pub proof fn add_pending(tracked &mut self, bytes: usize) -> (tracked t: Token)
        requires old(self).pending@.dom().finite(),
            forall|k: nat| old(self).pending@.contains_key(k) ==> k < old(self).next,
        ensures final(self).pending_token(t, bytes),
            final(self).pending.id() == old(self).pending.id(),
            final(self).charged == old(self).charged, final(self).words == old(self).words,
            final(self).occupied_id == old(self).occupied_id,
            final(self).available_id == old(self).available_id,
            final(self).next == old(self).next + 1,
            t.key() == old(self).next,
            final(self).pending@ == old(self).pending@.insert(t.key(), bytes),
            final(self).pending@.dom().finite(),
            forall|k: nat| final(self).pending@.contains_key(k) ==> k < final(self).next,
            final(self).reserved_sum() == old(self).reserved_sum() + bytes as nat,
    {
        let key = self.next;
        sum_insert(self.pending@, key, bytes);
        let tracked t = self.pending.insert(key, bytes);
        self.next = self.next + 1;
        t
    }

    /// Removes a reservation token.
    pub proof fn remove_pending(tracked &mut self, tracked t: Token, bytes: usize)
        requires old(self).pending@.dom().finite(), old(self).pending_token(t, bytes),
            forall|k: nat| old(self).pending@.contains_key(k) ==> k < old(self).next,
        ensures final(self).pending.id() == old(self).pending.id(),
            final(self).charged == old(self).charged, final(self).words == old(self).words,
            final(self).occupied_id == old(self).occupied_id,
            final(self).available_id == old(self).available_id,
            final(self).next == old(self).next,
            final(self).pending@ == old(self).pending@.remove(t.key()),
            final(self).pending@.dom().finite(),
            forall|k: nat| final(self).pending@.contains_key(k) ==> k < final(self).next,
            final(self).reserved_sum() + bytes as nat == old(self).reserved_sum(),
    {
        t.agree(&self.pending);
        sum_remove(self.pending@, t.key());
        self.pending.delete_points_to(t);
    }

    /// Moves a reservation into `charged` under the same key: the reservation
    /// token is consumed and a charge token of the same key and bytes is
    /// returned.
    pub proof fn commit_pending(tracked &mut self, tracked t: Token, bytes: usize) -> (tracked c: Token)
        requires old(self).pending@.dom().finite(), old(self).charged@.dom().finite(),
            old(self).pending@.dom().disjoint(old(self).charged@.dom()),
            old(self).pending_token(t, bytes),
            forall|k: nat| old(self).pending@.contains_key(k) ==> k < old(self).next,
            forall|k: nat| old(self).charged@.contains_key(k) ==> k < old(self).next,
        ensures final(self).charge_token(c, bytes), c.key() == t.key(),
            final(self).pending.id() == old(self).pending.id(),
            final(self).charged.id() == old(self).charged.id(),
            final(self).words == old(self).words,
            final(self).occupied_id == old(self).occupied_id,
            final(self).available_id == old(self).available_id,
            final(self).next == old(self).next,
            final(self).pending@ == old(self).pending@.remove(t.key()),
            final(self).charged@ == old(self).charged@.insert(t.key(), bytes),
            final(self).pending@.dom().finite(), final(self).charged@.dom().finite(),
            final(self).pending@.dom().disjoint(final(self).charged@.dom()),
            forall|k: nat| final(self).pending@.contains_key(k) ==> k < final(self).next,
            forall|k: nat| final(self).charged@.contains_key(k) ==> k < final(self).next,
            final(self).reserved_sum() + bytes as nat == old(self).reserved_sum(),
            final(self).charged_sum() == old(self).charged_sum() + bytes as nat,
    {
        let key = t.key();
        t.agree(&self.pending);
        sum_remove(self.pending@, key);
        sum_insert(self.charged@, key, bytes);
        self.pending.delete_points_to(t);
        let tracked c = self.charged.insert(key, bytes);
        c
    }

    /// Records a new charge of `bytes` and returns its token.
    pub proof fn add_charge(tracked &mut self, bytes: usize) -> (tracked t: Token)
        requires old(self).charged@.dom().finite(),
            forall|k: nat| old(self).charged@.contains_key(k) ==> k < old(self).next,
            forall|k: nat| old(self).pending@.contains_key(k) ==> k < old(self).next,
        ensures final(self).charge_token(t, bytes),
            final(self).charged.id() == old(self).charged.id(),
            final(self).pending == old(self).pending, final(self).words == old(self).words,
            final(self).occupied_id == old(self).occupied_id,
            final(self).available_id == old(self).available_id,
            final(self).next == old(self).next + 1,
            t.key() == old(self).next,
            final(self).charged@ == old(self).charged@.insert(t.key(), bytes),
            final(self).charged@.dom().finite(),
            forall|k: nat| final(self).charged@.contains_key(k) ==> k < final(self).next,
            forall|k: nat| final(self).pending@.contains_key(k) ==> k < final(self).next,
            final(self).charged_sum() == old(self).charged_sum() + bytes as nat,
    {
        let key = self.next;
        sum_insert(self.charged@, key, bytes);
        let tracked t = self.charged.insert(key, bytes);
        self.next = self.next + 1;
        t
    }

    /// Removes a charge token.
    pub proof fn remove_charge(tracked &mut self, tracked t: Token, bytes: usize)
        requires old(self).charged@.dom().finite(), old(self).charge_token(t, bytes),
            forall|k: nat| old(self).charged@.contains_key(k) ==> k < old(self).next,
        ensures final(self).charged.id() == old(self).charged.id(),
            final(self).pending == old(self).pending, final(self).words == old(self).words,
            final(self).occupied_id == old(self).occupied_id,
            final(self).available_id == old(self).available_id,
            final(self).next == old(self).next,
            final(self).charged@ == old(self).charged@.remove(t.key()),
            final(self).charged@.dom().finite(),
            forall|k: nat| final(self).charged@.contains_key(k) ==> k < final(self).next,
            final(self).charged_sum() + bytes as nat == old(self).charged_sum(),
    {
        t.agree(&self.charged);
        sum_remove(self.charged@, t.key());
        self.charged.delete_points_to(t);
    }
}

} // verus!
