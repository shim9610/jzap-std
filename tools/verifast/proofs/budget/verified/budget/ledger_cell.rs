//! One word of the local ledger. In every build this is exactly a
//! `Cell<usize>`: `new`, `get` and `set` forward to it, and `Debug` prints the
//! inner `Cell`. It is a crate type so that the verification build can attach
//! a permission to `get` and `set`.
#[cfg(not(verus_keep_ghost))]
use core::cell::Cell;
use core::fmt;

#[cfg(not(verus_keep_ghost))]
#[repr(transparent)]
pub(super) struct LedgerCell(Cell<usize>);
/*@
// VeriFast 26.10 resolves the ghost declarations of this file at the crate root,
// so they carry their full path. The ownership of a ledger word is that of a
// usize (trivial).
pred <budget::ledger_cell::LedgerCell>.own(t, c) = true;
lem budget::ledger_cell::LedgerCell_drop()
    req <budget::ledger_cell::LedgerCell>.own(?t, ?c);
    ens <std::cell::Cell<usize>>.own(t, c.0);
{
    open <budget::ledger_cell::LedgerCell>.own(t, c);
    close usize_own(t, std::cell::Cell_value(c.0));
    std::cell::close_Cell_own::<usize>(t, c.0);
}
@*/
#[cfg(not(verus_keep_ghost))]
impl LedgerCell {
    #[inline]
    pub(super) const fn new(value: usize) -> Self
    //@ req true;
    //@ ens std::cell::Cell_value(result.0) == value;
    //@ on_unwind_ens false;
    //@ safety_proof { let outcome = call(); match outcome { returning(r) => { close <budget::ledger_cell::LedgerCell>.own(_t, r); } unwinding => {} } }
    {
        Self(Cell::new(value))
    }
    #[inline]
    pub(super) unsafe fn get(&self) -> usize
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
    #[inline]
    pub(super) unsafe fn set(&self, value: usize)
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
#[cfg(not(verus_keep_ghost))]
impl fmt::Debug for LedgerCell {
    #[inline]
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        fmt::Debug::fmt(&self.0, f)
    }
}

// Verification build only (`verus_keep_ghost`): the same three methods over a
// vstd `PCell<usize>`, each taking the ghost ledger (or, for `new`, the
// opening slots) as an extra parameter, so that every read and write needs
// the tracked permission of the word. Correspondence: the real-build `new`,
// `get` and `set` above are proved by actual-Rust Kani over every `usize`
// (module `proofs`) to meet the clauses of the specifications below;
// scripts/ledger_cell_spec.py pins both sides.
