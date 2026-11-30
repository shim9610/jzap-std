// Minimal reproduction (issue #16 unit 2, 2026-11-30; not a product file, not a proof).
// VeriFast 26.10 checks the specification of a `Drop::drop` impl against the
// prototype of `Drop::drop` ("Function prototype implementation check"). A
// functional specification of a ledger `Drop` body (here: `available` grows by
// exactly `bytes`) needs a points-to of the ledger word and a value fact, which
// the prototype's precondition (the type's `own` predicate) does not provide
// unless the ledger invariant itself is in that predicate. That route is the
// earlier budget proof, whose port to `LedgerCell` fails at the struct rebuild
// of `MemoryBudget` (verifast.md, "Port to the ledger cell wrapper"); it was not
// tried again here. Expected result:
//   error: No matching heap chunks: Reservation_budget<'a>(self, _)
//   note: Function '<Reservation<'a> as core::ops::Drop>::drop': Function prototype implementation check
// Run (after tools/verifast/setup.py), from a scratch copy of this file as src/lib.rs:
//   verifast -skip_specless_fns -allow_dead_code -rustc_args '--edition=2024' src/lib.rs
#![no_std]
#![feature(negative_impls)]
use core::cell::Cell;
#[repr(transparent)]
pub struct LedgerCell(Cell<usize>);
/*@
pred <LedgerCell>.own(t, c) = true;
lem LedgerCell_drop()
    req LedgerCell_own(?t, ?c);
    ens <std::cell::Cell<usize>>.own(t, c.0);
{
    open LedgerCell_own(t, c);
    close usize_own(t, std::cell::Cell_value(c.0));
    std::cell::close_Cell_own::<usize>(t, c.0);
}
lem init_ref_LedgerCell(p: *LedgerCell)
    req ref_init_perm(p, ?x);
    ens ref_initialized(p);
{
    open_ref_init_perm_LedgerCell(p);
    std::cell::init_ref_Cell(&(*p).0);
    close_ref_initialized_LedgerCell(p, 1);
}
@*/
impl LedgerCell {
    pub unsafe fn get(&self) -> usize
    //@ req [?f](*ref_origin(self) |-> ?c);
    //@ ens [f](*ref_origin(self) |-> c) &*& result == std::cell::Cell_value(c.0);
    //@ on_unwind_ens false;
    {
        //@ open_points_to(ref_origin(self));
        //@ points_to_limits(&(*ref_origin(self)).0);
        //@ let p = precreate_ref(&(*self).0);
        //@ std::cell::init_ref_Cell(p);
        //@ leak ref_initialized(p);
        let r = self.0.get();
        //@ close_points_to(ref_origin(self), f);
        r
    }
    pub unsafe fn set(&self, value: usize)
    //@ req *ref_origin(self) |-> ?c;
    //@ ens (*ref_origin(self)).0 |-> ?c1 &*& std::cell::Cell_value(c1) == value;
    //@ on_unwind_ens false;
    {
        //@ open_points_to(ref_origin(self));
        //@ points_to_limits(&(*ref_origin(self)).0);
        //@ let p = precreate_ref(&(*self).0);
        //@ std::cell::init_ref_Cell(p);
        //@ leak ref_initialized(p);
        self.0.set(value)
    }
}
pub struct MemoryBudget { limit: usize, occupied: LedgerCell, available: LedgerCell }
impl !Sync for MemoryBudget {}
pub struct Reservation<'a> { budget: &'a MemoryBudget, bytes: usize }
impl<'a> !Send for Reservation<'a> {}
/*@
pred <MemoryBudget>.own(t, b) = true;
lem MemoryBudget_drop()
    req MemoryBudget_own(?t, ?b);
    ens <LedgerCell>.own(t, b.occupied) &*& <LedgerCell>.own(t, b.available);
{
    open MemoryBudget_own(t, b);
    close LedgerCell_own(t, b.occupied);
    close LedgerCell_own(t, b.available);
}
pred<'a> <Reservation<'a>>.own(t, r) = true;
lem Reservation_own_mono<'a0, 'a1>()
    req Reservation_own::<'a0>(?t, ?v) &*& lifetime_inclusion('a1, 'a0) == true;
    ens Reservation_own::<'a1>(t, Reservation::<'a1> { budget: v.budget, bytes: upcast(v.bytes) });
{
    open Reservation_own::<'a0>(t, v);
    close Reservation_own::<'a1>(t, Reservation::<'a1> { budget: v.budget, bytes: upcast(v.bytes) });
}
@*/
fn credit(a: usize, b: usize) -> usize
//@ req true;
//@ ens if a + b <= usize::MAX { result == a + b } else { true };
//@ on_unwind_ens false;
{ a.wrapping_add(b) }
impl<'a> Drop for Reservation<'a> {
    fn drop(&mut self)
    //@ req thread_token(?t) &*& (*self).budget |-> ?b &*& (*self).bytes |-> ?n &*& (*ref_origin(b)).available |-> ?c &*& std::cell::Cell_value(c.0) + n <= usize::MAX;
    //@ ens thread_token(t) &*& (*self).budget |-> b &*& (*self).bytes |-> n &*& (*ref_origin(b)).available.0 |-> ?c1 &*& std::cell::Cell_value(c1) == std::cell::Cell_value(c.0) + n;
    {
        unsafe { self.budget.available.set(credit(self.budget.available.get(), self.bytes)) }
    }
}
