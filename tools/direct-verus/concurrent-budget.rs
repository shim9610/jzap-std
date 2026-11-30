// Verified callers of the directly verified concurrent ledger
// (src/budget/concurrent.rs over the relaxed projection
// src/budget/concurrent/ledger_atomic.rs): a budget is created, one
// reservation is committed and its charge dropped through the pinned `Drop`
// model, and a second reservation is cancelled through the other model. The
// ledger predicate (`used` is the sum of the live tokens and at most the limit)
// is the wrapper's atomic invariant and holds at every step; `used()` and
// `available()` are related to no ghost state, so nothing is asserted about
// their values. Nothing here is trusted.
use vstd::prelude::*;
use crate::budget::ConcurrentMemoryBudget;
use crate::budget::ledger_ghost::Token;
verus! {
fn concurrent_lifecycle(limit: usize, bytes: usize) {
    let budget = ConcurrentMemoryBudget::new(limit);
    let mut t: Tracked<Option<Token>> = Tracked(None);
    match budget.reserve(bytes, &mut t) {
        Ok(res) => {
            let tracked token = t.get().tracked_unwrap();
            let mut charge = res.commit();
            charge.drop_model(Tracked(token));
        }
        Err(_) => {}
    }
    let mut t2: Tracked<Option<Token>> = Tracked(None);
    match budget.reserve(bytes, &mut t2) {
        Ok(res) => {
            let tracked token = t2.get().tracked_unwrap();
            let mut res = res;
            res.drop_model(Tracked(token));
        }
        Err(_) => {}
    }
    let _used = budget.used();
    let _available = budget.available();
}
}
