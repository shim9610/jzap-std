// Refinement of the owner-credit projection by the product ledger ghost
// (issue #16 unit 2, docs/premise-proofs.md, "Owner-credit refinement").
//
// The model `Ledger` and its transitions (budget-ledger.rs) and the four credit
// contracts (tools/memory-proof/owner-credit.verus.rs) are included unchanged.
// `abs` maps the ghost state of the real `MemoryBudget` (src/budget.rs with
// src/budget/ledger_ghost.rs, the same files the `local-budget` target
// verifies) to a model `Ledger`: the model key of a reservation or charge is
// the key of its product `Token`, an entry of a `GhostMapAuth`.
//
// Part 1 shows, for each product ledger operation, that the model transition
// applied to the abstraction of the pre-state equals the abstraction of the
// post-state (the model's `requires` are checked at the call, the equality is
// asserted on the value the model function returns). Part 2 states the
// `requires`/`ensures` of the four credit contracts as spec predicates (their
// text is pinned to the projection by scripts/ledger_refinement.py) and proves
// them for real product calls. Nothing here is trusted or assumed.
include!("budget-ledger.rs");
include!("../memory-proof/owner-credit.verus.rs");
use crate::budget::ledger_ghost::{LedgerGhost, Token, sum};
use crate::budget::{Charge, MemoryBudget, Reservation};
verus! {

// ---------------------------------------------------------------- abstraction
spec fn credits(m: Map<nat, usize>, budget: nat) -> Map<nat, Credit> {
    Map::new(m.dom(), |k: nat| Credit { budget, bytes: m[k] })
}

spec fn abs(b: &MemoryBudget, g: LedgerGhost, id: nat) -> Ledger {
    Ledger {
        budget: id,
        limit: b.spec_limit(),
        occupied: g.occupied_value(),
        available: g.available_value(),
        pending: credits(g.pending@, id),
        charged: credits(g.charged@, id),
    }
}

/// The model credit a product charge token stands for.
spec fn credit_of(t: Token, id: nat) -> AllocationCredit {
    AllocationCredit { key: t.key(), policy: id, bytes: t.value() }
}

proof fn credit_sum_is_sum(m: Map<nat, usize>, budget: nat)
    requires m.dom().finite(),
    ensures credit_sum(credits(m, budget), budget) == sum(m),
    decreases m.dom().len(),
{
    let c = credits(m, budget);
    assert(c.dom() =~= m.dom());
    if !m.dom().is_empty() {
        let key = choose|key: nat| m.dom().contains(key);
        assert(credits(m.remove(key), budget) =~= c.remove(key));
        credit_sum_is_sum(m.remove(key), budget);
    }
}

proof fn credits_insert(m: Map<nat, usize>, budget: nat, key: nat, bytes: usize)
    ensures credits(m.insert(key, bytes), budget) == credits(m, budget).insert(key, Credit { budget, bytes }),
{
    assert(credits(m.insert(key, bytes), budget) =~= credits(m, budget).insert(key, Credit { budget, bytes }));
}

proof fn credits_remove(m: Map<nat, usize>, budget: nat, key: nat)
    ensures credits(m.remove(key), budget) == credits(m, budget).remove(key),
{
    assert(credits(m.remove(key), budget) =~= credits(m, budget).remove(key));
}

/// A well-formed model ledger is determined by its budget, limit and maps.
proof fn determined(a: Ledger, b: Ledger)
    requires a.wf(), b.wf(), a.budget == b.budget, a.limit == b.limit,
        a.pending == b.pending, a.charged == b.charged,
    ensures a == b,
{
}

/// The abstraction of a well-formed product ledger is a well-formed model ledger.
proof fn abs_wf(b: &MemoryBudget, g: LedgerGhost, id: nat)
    requires b.wf(g),
    ensures abs(b, g, id).wf(),
{
    b.ledger_balance(g);
    credit_sum_is_sum(g.pending@, id);
    credit_sum_is_sum(g.charged@, id);
    assert(credits(g.pending@, id).dom() =~= g.pending@.dom());
    assert(credits(g.charged@, id).dom() =~= g.charged@.dom());
}

/// A live product charge token is an owned credit of the abstraction.
proof fn token_owns(b: &MemoryBudget, tracked g: &LedgerGhost, tracked t: &Token, bytes: usize, id: nat)
    requires b.wf(*g), g.charge_token(*t, bytes),
    ensures owns(abs(b, *g, id), credit_of(*t, id)), credit_of(*t, id).bytes == bytes,
{
    abs_wf(b, *g, id);
    b.ledger_balance(*g);
    t.agree(&g.charged);
}

// ------------------------------------------------- part 1: each product step
/// `MemoryBudget::reserve` refines `ledger_reserve` (success) and is the
/// identity on refusal.
fn refined_reserve<'a>(budget: &'a MemoryBudget, bytes: usize, g: &mut Tracked<LedgerGhost>,
    t: &mut Tracked<Option<Token>>, Ghost(id): Ghost<nat>) -> (r: Result<Reservation<'a>, crate::Error>)
    requires budget.wf(old(g)@), old(t)@.is_none(),
    ensures budget.wf(final(g)@), final(g)@.same_ledger(old(g)@),
        match r {
            Ok(res) => res.of(budget, bytes) && final(t)@.is_some()
                && final(g)@.pending_token(final(t)@.unwrap(), bytes)
                && bytes <= abs(budget, old(g)@, id).available
                && !abs(budget, old(g)@, id).pending.dom().contains(final(t)@.unwrap().key())
                && !abs(budget, old(g)@, id).charged.dom().contains(final(t)@.unwrap().key())
                && abs(budget, final(g)@, id).pending == abs(budget, old(g)@, id).pending.insert(
                    final(t)@.unwrap().key(), Credit { budget: id, bytes })
                && abs(budget, final(g)@, id).charged == abs(budget, old(g)@, id).charged,
            Err(_) => bytes > abs(budget, old(g)@, id).available
                && abs(budget, final(g)@, id) == abs(budget, old(g)@, id) && final(t)@.is_none(),
        },
{
    let ghost pre = g@;
    let r = budget.reserve(bytes, g, t);
    proof {
        abs_wf(budget, pre, id);
        abs_wf(budget, g@, id);
        if r.is_ok() {
            let key = t@.unwrap().key();
            credits_insert(pre.pending@, id, key, bytes);
            let m = ledger_reserve(abs(budget, pre, id), key, bytes);
            determined(abs(budget, g@, id), m);
            assert(abs(budget, g@, id) == m);
        }
    }
    r
}

/// `Reservation::commit` refines `ledger_commit` under the reservation's key.
fn refined_commit<'a>(budget: &'a MemoryBudget, res: Reservation<'a>, g: &mut Tracked<LedgerGhost>,
    token: Tracked<Token>, c: &mut Tracked<Option<Token>>, Ghost(id): Ghost<nat>) -> (r: Charge<'a>)
    requires res.spec_budget() == budget, res.held(old(g)@, token@), old(c)@.is_none(),
    ensures budget.wf(final(g)@), final(g)@.same_ledger(old(g)@),
        r.of(budget, res.spec_bytes()), final(c)@.is_some(),
        final(g)@.charge_token(final(c)@.unwrap(), res.spec_bytes()),
        final(c)@.unwrap().key() == token@.key(),
        abs(budget, old(g)@, id).pending.dom().contains(token@.key()),
        abs(budget, final(g)@, id).pending == abs(budget, old(g)@, id).pending.remove(token@.key()),
        abs(budget, final(g)@, id).charged == abs(budget, old(g)@, id).charged.insert(
            token@.key(), abs(budget, old(g)@, id).pending[token@.key()]),
        owns(abs(budget, final(g)@, id), credit_of(final(c)@.unwrap(), id)),
{
    let ghost pre = g@;
    let ghost key = token@.key();
    let ghost bytes = res.spec_bytes();
    proof {
        budget.ledger_balance(pre);
        token.borrow().agree(&g.borrow().pending);
    }
    let r = res.commit(g, token, c);
    proof {
        abs_wf(budget, pre, id);
        abs_wf(budget, g@, id);
        credits_remove(pre.pending@, id, key);
        credits_insert(pre.charged@, id, key, bytes);
        let m = ledger_commit(abs(budget, pre, id), key);
        determined(abs(budget, g@, id), m);
        assert(abs(budget, g@, id) == m);
        token_owns(budget, g.borrow(), c.borrow().tracked_borrow(), bytes, id);
    }
    r
}

/// The `Reservation` `Drop` body (through its pinned model) refines `ledger_cancel`.
fn refined_cancel<'a>(budget: &'a MemoryBudget, res: Reservation<'a>, g: &mut Tracked<LedgerGhost>,
    token: Tracked<Token>, Ghost(id): Ghost<nat>)
    requires res.spec_budget() == budget, res.held(old(g)@, token@),
    ensures budget.wf(final(g)@), final(g)@.same_ledger(old(g)@),
        abs(budget, old(g)@, id).pending.dom().contains(token@.key()),
        abs(budget, final(g)@, id).pending == abs(budget, old(g)@, id).pending.remove(token@.key()),
        abs(budget, final(g)@, id).charged == abs(budget, old(g)@, id).charged,
{
    let ghost pre = g@;
    let ghost key = token@.key();
    proof {
        budget.ledger_balance(pre);
        token.borrow().agree(&g.borrow().pending);
    }
    let mut res = res;
    res.drop_model(g, token);
    // The model stands for the `Drop` body; the value is not dropped again.
    core::mem::forget(res);
    proof {
        abs_wf(budget, pre, id);
        abs_wf(budget, g@, id);
        credits_remove(pre.pending@, id, key);
        let m = ledger_cancel(abs(budget, pre, id), key);
        determined(abs(budget, g@, id), m);
        assert(abs(budget, g@, id) == m);
    }
}

/// `MemoryBudget::release` refines `ledger_release` under the charge's key.
fn refined_release(budget: &MemoryBudget, bytes: usize, g: &mut Tracked<LedgerGhost>,
    token: Tracked<Token>, Ghost(id): Ghost<nat>)
    requires budget.wf(old(g)@), old(g)@.charge_token(token@, bytes),
    ensures budget.wf(final(g)@), final(g)@.same_ledger(old(g)@),
        owns(abs(budget, old(g)@, id), credit_of(token@, id)),
        abs(budget, final(g)@, id).pending == abs(budget, old(g)@, id).pending,
        abs(budget, final(g)@, id).charged == abs(budget, old(g)@, id).charged.remove(token@.key()),
{
    let ghost pre = g@;
    let ghost key = token@.key();
    proof { token_owns(budget, g.borrow(), token.borrow(), bytes, id); }
    budget.release(bytes, g, token);
    proof {
        abs_wf(budget, pre, id);
        abs_wf(budget, g@, id);
        credits_remove(pre.charged@, id, key);
        let m = ledger_release(abs(budget, pre, id), key);
        determined(abs(budget, g@, id), m);
        assert(abs(budget, g@, id) == m);
    }
}

// ------------------------------------- part 2: the four contracts as theorems
// Each predicate is the `requires` or the `ensures` of the contract of the same
// name in tools/memory-proof/owner-credit.verus.rs, clause for clause
// (pinned by scripts/ledger_refinement.py).
spec fn allocation_credit_requires(l: Ledger, key: nat, bytes: usize) -> bool {
    l.wf() && bytes<=l.available
    && !l.pending.dom().contains(key) && !l.charged.dom().contains(key)
}
spec fn allocation_credit_ensures(l: Ledger, key: nat, bytes: usize, accepted: bool,
    r: (Ledger, Option<AllocationCredit>)) -> bool {
    r.0.wf() && r.0.budget==l.budget && r.0.limit==l.limit
    && (accepted ==> r.1.is_some() && owns(r.0,r.1.unwrap())
        && r.1.unwrap().bytes==bytes && r.1.unwrap().key==key)
    && (!accepted ==> r.1.is_none() && r.0.charged==l.charged)
    && (r.0.charged.dom().contains(key) <==> accepted)
}
spec fn reallocation_credit_requires(l: Ledger, old: AllocationCredit, key: nat, new_bytes: usize) -> bool {
    owns(l,old) && new_bytes<=l.available
    && !l.pending.dom().contains(key) && !l.charged.dom().contains(key)
}
spec fn reallocation_credit_ensures(l: Ledger, old: AllocationCredit, key: nat, new_bytes: usize,
    accepted: bool, r: (Ledger, AllocationCredit)) -> bool {
    owns(r.0,r.1) && r.0.budget==l.budget && r.0.limit==l.limit
    && (accepted ==> r.1.key==key && r.1.bytes==new_bytes && !r.0.charged.dom().contains(old.key))
    && (!accepted ==> r.1==old && r.0.charged==l.charged)
}
spec fn transferred_credit_requires(l: Ledger, c: AllocationCredit, new_policy: nat, new_bytes: usize) -> bool {
    owns(l,c) && new_policy==c.policy && new_bytes==c.bytes
}
spec fn transferred_credit_ensures(l: Ledger, c: AllocationCredit, new_policy: nat, new_bytes: usize,
    r: AllocationCredit) -> bool {
    owns(l,r) && r.key==c.key && r.policy==new_policy && r.bytes==new_bytes
}
spec fn released_credit_requires(l: Ledger, c: AllocationCredit) -> bool {
    owns(l,c)
}
spec fn released_credit_ensures(l: Ledger, c: AllocationCredit, r: Ledger) -> bool {
    r.wf() && !r.charged.dom().contains(c.key)
    && r.budget==l.budget && r.limit==l.limit
    && c.bytes<=l.occupied
}

/// `allocation_credit` over the product: a reservation of `bytes`, then the
/// commit (accepted) or the `Drop` model of the reservation (refused). The
/// model key is the product token's key, returned as `r.1`.
fn product_allocation_credit<'a>(budget: &'a MemoryBudget, bytes: usize, accepted: bool,
    g: &mut Tracked<LedgerGhost>, c: &mut Tracked<Option<Token>>, Ghost(id): Ghost<nat>)
    -> (r: (Option<Charge<'a>>, Ghost<nat>))
    requires budget.wf(old(g)@), old(c)@.is_none(), bytes <= abs(budget, old(g)@, id).available,
    ensures budget.wf(final(g)@), final(g)@.same_ledger(old(g)@),
        allocation_credit_requires(abs(budget, old(g)@, id), r.1@, bytes),
        allocation_credit_ensures(abs(budget, old(g)@, id), r.1@, bytes, accepted,
            (abs(budget, final(g)@, id),
             if accepted { Some(credit_of(final(c)@.unwrap(), id)) } else { None })),
        accepted ==> final(c)@.is_some() && final(g)@.charge_token(final(c)@.unwrap(), bytes)
            && r.0.is_some() && r.0.unwrap().of(budget, bytes),
        !accepted ==> r.0.is_none(),
{
    let ghost pre = g@;
    proof { abs_wf(budget, pre, id); }
    let mut t: Tracked<Option<Token>> = Tracked(None);
    let res = match refined_reserve(budget, bytes, g, &mut t, Ghost(id)) {
        Ok(res) => res,
        Err(_) => { proof { assert(false); } return (None, Ghost(0)); }
    };
    let ghost key = t@.unwrap().key();
    let tracked token = t.get().tracked_unwrap();
    proof {
        // The contract's own requires hold on the abstraction.
        let _ = allocation_credit(abs(budget, pre, id), key, bytes, accepted);
    }
    if accepted {
        let charge = refined_commit(budget, res, g, Tracked(token), c, Ghost(id));
        proof { abs_wf(budget, g@, id); }
        (Some(charge), Ghost(key))
    } else {
        refined_cancel(budget, res, g, Tracked(token), Ghost(id));
        proof { abs_wf(budget, g@, id); }
        (None, Ghost(key))
    }
}

/// `reallocation_credit` over the product: a reservation of `new_bytes`; on
/// acceptance its commit and the release of the old charge, otherwise the
/// reservation's `Drop` model. `prior` is the live charge token of the old
/// allocation.
fn product_reallocation_credit<'a>(budget: &'a MemoryBudget, old_bytes: usize, new_bytes: usize,
    accepted: bool, g: &mut Tracked<LedgerGhost>, prior: Tracked<Token>, c: &mut Tracked<Option<Token>>,
    Ghost(id): Ghost<nat>) -> (r: (Option<Charge<'a>>, Ghost<nat>))
    requires budget.wf(old(g)@), old(g)@.charge_token(prior@, old_bytes), old(c)@.is_none(),
        new_bytes <= abs(budget, old(g)@, id).available,
    ensures budget.wf(final(g)@), final(g)@.same_ledger(old(g)@),
        reallocation_credit_requires(abs(budget, old(g)@, id), credit_of(prior@, id), r.1@, new_bytes),
        reallocation_credit_ensures(abs(budget, old(g)@, id), credit_of(prior@, id), r.1@, new_bytes, accepted,
            (abs(budget, final(g)@, id),
             if accepted { credit_of(final(c)@.unwrap(), id) } else { credit_of(prior@, id) })),
        accepted ==> final(c)@.is_some() && final(g)@.charge_token(final(c)@.unwrap(), new_bytes)
            && r.0.is_some() && r.0.unwrap().of(budget, new_bytes),
        !accepted ==> r.0.is_none(),
{
    let ghost pre = g@;
    let ghost old_credit = credit_of(prior@, id);
    proof {
        abs_wf(budget, pre, id);
        token_owns(budget, g.borrow(), prior.borrow(), old_bytes, id);
    }
    let mut t: Tracked<Option<Token>> = Tracked(None);
    let res = match refined_reserve(budget, new_bytes, g, &mut t, Ghost(id)) {
        Ok(res) => res,
        Err(_) => { proof { assert(false); } return (None, Ghost(0)); }
    };
    let ghost key = t@.unwrap().key();
    let tracked token = t.get().tracked_unwrap();
    proof {
        let _ = reallocation_credit(abs(budget, pre, id), old_credit, key, new_bytes, accepted);
        // The old charge survives the reservation.
        assert(abs(budget, g@, id).charged == abs(budget, pre, id).charged);
    }
    if accepted {
        let ghost mid = g@;
        let charge = refined_commit(budget, res, g, Tracked(token), c, Ghost(id));
        proof {
            abs_wf(budget, g@, id);
            assert(prior@.key() != key);
            assert(abs(budget, g@, id).charged[prior@.key()] == abs(budget, mid, id).charged[prior@.key()]);
            assert(g@.charged@.contains_key(prior@.key()) && g@.charged@[prior@.key()] == old_bytes);
            prior.borrow().agree(&g.borrow().charged);
        }
        let ghost after_commit = g@;
        let ghost new_token = c@.unwrap();
        refined_release(budget, old_bytes, g, prior, Ghost(id));
        proof {
            abs_wf(budget, g@, id);
            assert(new_token.key() != old_credit.key);
            assert(abs(budget, g@, id).charged[new_token.key()] == abs(budget, after_commit, id).charged[new_token.key()]);
        }
        (Some(charge), Ghost(key))
    } else {
        refined_cancel(budget, res, g, Tracked(token), Ghost(id));
        proof { abs_wf(budget, g@, id); }
        (None, Ghost(key))
    }
}

/// `transferred_credit` over the product: a charge token moved to a new owner
/// with the same policy and bytes is an owned credit of the same ledger.
proof fn product_transferred_credit(budget: &MemoryBudget, tracked g: &LedgerGhost, tracked t: &Token,
    bytes: usize, id: nat, new_policy: nat, new_bytes: usize) -> (r: AllocationCredit)
    requires budget.wf(*g), g.charge_token(*t, bytes), new_policy == id, new_bytes == bytes,
    ensures transferred_credit_requires(abs(budget, *g, id), credit_of(*t, id), new_policy, new_bytes),
        transferred_credit_ensures(abs(budget, *g, id), credit_of(*t, id), new_policy, new_bytes, r),
        r == credit_of(*t, id),
{
    token_owns(budget, g, t, bytes, id);
    transferred_credit(abs(budget, *g, id), credit_of(*t, id), new_policy, new_bytes);
    credit_of(*t, id)
}

/// `released_credit` over the product: `MemoryBudget::release` of a live
/// charge token (the body of the `Charge` `Drop` and of `Accounting::release`
/// for a local ledger).
fn product_released_credit(budget: &MemoryBudget, bytes: usize, g: &mut Tracked<LedgerGhost>,
    token: Tracked<Token>, Ghost(id): Ghost<nat>)
    requires budget.wf(old(g)@), old(g)@.charge_token(token@, bytes),
    ensures budget.wf(final(g)@), final(g)@.same_ledger(old(g)@),
        released_credit_requires(abs(budget, old(g)@, id), credit_of(token@, id)),
        released_credit_ensures(abs(budget, old(g)@, id), credit_of(token@, id), abs(budget, final(g)@, id)),
{
    let ghost pre = g@;
    proof {
        abs_wf(budget, pre, id);
        token_owns(budget, g.borrow(), token.borrow(), bytes, id);
        let _ = released_credit(abs(budget, pre, id), credit_of(token@, id));
        owned_credit_bound(abs(budget, pre, id).charged, token@.key(), id, abs(budget, pre, id).occupied);
    }
    refined_release(budget, bytes, g, token, Ghost(id));
    proof { abs_wf(budget, g@, id); }
}

/// The `Charge` `Drop` body (through its pinned model) refines `ledger_release`.
fn refined_charge_drop<'a>(budget: &'a MemoryBudget, charge: Charge<'a>, g: &mut Tracked<LedgerGhost>,
    token: Tracked<Token>, Ghost(id): Ghost<nat>)
    requires charge.spec_budget() == budget, charge.held(old(g)@, token@),
    ensures budget.wf(final(g)@), final(g)@.same_ledger(old(g)@),
        released_credit_requires(abs(budget, old(g)@, id), credit_of(token@, id)),
        released_credit_ensures(abs(budget, old(g)@, id), credit_of(token@, id), abs(budget, final(g)@, id)),
        abs(budget, final(g)@, id).pending == abs(budget, old(g)@, id).pending,
        abs(budget, final(g)@, id).charged == abs(budget, old(g)@, id).charged.remove(token@.key()),
{
    let ghost pre = g@;
    let ghost key = token@.key();
    let ghost bytes = charge.spec_bytes();
    proof {
        abs_wf(budget, pre, id);
        token_owns(budget, g.borrow(), token.borrow(), bytes, id);
        owned_credit_bound(abs(budget, pre, id).charged, key, id, abs(budget, pre, id).occupied);
    }
    let mut charge = charge;
    charge.drop_model(g, token);
    core::mem::forget(charge);
    proof {
        abs_wf(budget, g@, id);
        credits_remove(pre.charged@, id, key);
        let m = ledger_release(abs(budget, pre, id), key);
        determined(abs(budget, g@, id), m);
        assert(abs(budget, g@, id) == m);
    }
}

// --------------------------------------------- non-vacuity: a verified client
/// The theorems are callable on a real budget fresh from `MemoryBudget::new`:
/// an accepted allocation, a reallocation of its charge, the release of the
/// new charge, and a refused allocation of 0 bytes.
fn refinement_lifecycle(limit: usize, bytes: usize, id: nat)
    requires bytes <= limit,
{
    use crate::budget::ledger_ghost::LedgerOpening;
    let tracked opening = LedgerOpening { first: None, second: None };
    let mut o = Tracked(opening);
    let budget = MemoryBudget::new(limit, &mut o);
    let tracked ledger = budget.open_ledger(o.get());
    let mut g: Tracked<LedgerGhost> = Tracked(ledger);
    proof { abs_wf(&budget, g@, id); }
    let mut c: Tracked<Option<Token>> = Tracked(None);
    let (charge, _key) = product_allocation_credit(&budget, bytes, true, &mut g, &mut c, Ghost(id));
    let charge = match charge {
        Some(charge) => charge,
        None => { proof { assert(false); } return; }
    };
    let tracked token = c.get().tracked_unwrap();
    proof {
        let _ = product_transferred_credit(&budget, g.borrow(), &token, bytes, id, id, bytes);
        budget.ledger_balance(g@);
        abs_wf(&budget, g@, id);
    }
    // The model available bytes are 0 here: a reallocation to 0 bytes.
    let mut c2: Tracked<Option<Token>> = Tracked(None);
    let (moved, _key2) = product_reallocation_credit(&budget, bytes, 0, true, &mut g, Tracked(token), &mut c2, Ghost(id));
    charge.retain();
    let moved = match moved {
        Some(moved) => moved,
        None => { proof { assert(false); } return; }
    };
    let tracked token2 = c2.get().tracked_unwrap();
    refined_charge_drop(&budget, moved, &mut g, Tracked(token2), Ghost(id));
    proof { abs_wf(&budget, g@, id); }
    let mut c3: Tracked<Option<Token>> = Tracked(None);
    let (refused, _key3) = product_allocation_credit(&budget, 0, false, &mut g, &mut c3, Ghost(id));
    proof { assert(refused.is_none()); }
}
}
