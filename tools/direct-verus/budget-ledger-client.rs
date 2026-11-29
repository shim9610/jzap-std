// Verified callers of the directly verified local ledger (src/budget.rs with
// the ghost parameters of src/budget/ledger_ghost.rs): a budget is opened,
// one reservation is committed, the charge is dropped through the pinned
// `Drop` model, and a second reservation is cancelled through the other
// `Drop` model. The tokens are the only way to call `commit`, `release` and
// the two models; nothing here is trusted.
use crate::budget::MemoryBudget;
use crate::budget::ledger_ghost::{LedgerGhost, LedgerOpening, Token};
verus! {
fn ledger_lifecycle(limit: usize, bytes: usize)
    requires bytes <= limit,
{
    let tracked opening = LedgerOpening { first: None, second: None };
    let mut o = Tracked(opening);
    let budget = MemoryBudget::new(limit, &mut o);
    let tracked ledger = budget.open_ledger(o.get());
    let mut g: Tracked<LedgerGhost> = Tracked(ledger);
    let mut t: Tracked<Option<Token>> = Tracked(None);
    let r = budget.reserve(bytes, &mut g, &mut t);
    let res = match r {
        Ok(res) => res,
        Err(_) => { assert(false); return; }
    };
    let v1 = budget.reserved(&g);
    assert(v1 == bytes);
    let tracked token = t.get().tracked_unwrap();
    let mut c: Tracked<Option<Token>> = Tracked(None);
    let mut charge = res.commit(&mut g, Tracked(token), &mut c);
    let v2 = budget.occupied(&g);
    assert(v2 == bytes);
    let v3 = budget.reserved(&g);
    assert(v3 == 0);
    let tracked charge_token = c.get().tracked_unwrap();
    charge.drop_model(&mut g, Tracked(charge_token));
    let v4 = budget.occupied(&g);
    assert(v4 == 0);
    proof { budget.ledger_balance(g@); }
    let v5 = budget.available(&g);
    assert(v5 == limit);

    let mut t2: Tracked<Option<Token>> = Tracked(None);
    let r2 = budget.reserve(bytes, &mut g, &mut t2);
    let mut res2 = match r2 {
        Ok(res) => res,
        Err(_) => { assert(false); return; }
    };
    proof { budget.ledger_balance(g@); }
    let v6 = budget.available(&g);
    assert(v6 == limit - bytes);
    let tracked token2 = t2.get().tracked_unwrap();
    res2.drop_model(&mut g, Tracked(token2));
    let v7 = budget.available(&g);
    assert(v7 == limit);
    let v8 = budget.reserved(&g);
    assert(v8 == 0);
}
}
