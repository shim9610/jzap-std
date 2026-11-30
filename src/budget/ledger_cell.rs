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
#[cfg(not(verus_keep_ghost))]
impl LedgerCell {
    #[inline]
    pub(super) const fn new(value: usize) -> Self {
        Self(Cell::new(value))
    }
    #[inline]
    pub(super) fn get(&self) -> usize {
        self.0.get()
    }
    #[inline]
    pub(super) fn set(&self, value: usize) {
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

#[cfg(all(kani, not(verus_keep_ghost)))]
mod proofs {
    // Actual-Rust Kani proofs of the real-build form above over every machine
    // word (instantiated-kani, docs/premise-proofs.md, unit 2, "LedgerCell:
    // real-build form"). The asserted clauses are pinned against the Verus
    // form's specifications below by scripts/ledger_cell_spec.py.
    use super::LedgerCell;
    #[kani::proof]
    fn ledger_cell_new_holds_every_word() {
        let value: usize = kani::any();
        let cell = LedgerCell::new(value);
        assert!(cell.get() == value);
    }
    #[kani::proof]
    fn ledger_cell_get_reads_without_writing() {
        let value: usize = kani::any();
        let cell = LedgerCell::new(value);
        let first = cell.get();
        assert!(first == value && cell.get() == value);
    }
    #[kani::proof]
    fn ledger_cell_set_stores_every_word_and_leaves_other_cells() {
        let value: usize = kani::any();
        let other_value: usize = kani::any();
        let stored: usize = kani::any();
        let cell = LedgerCell::new(value);
        let other = LedgerCell::new(other_value);
        cell.set(stored);
        assert!(cell.get() == stored && other.get() == other_value);
    }
    #[kani::proof]
    fn ledger_cell_debug_reads_without_writing() {
        struct Sink;
        impl core::fmt::Write for Sink {
            fn write_str(&mut self, _: &str) -> core::fmt::Result {
                Ok(())
            }
        }
        let value: usize = kani::any();
        let cell = LedgerCell::new(value);
        let _ = core::fmt::write(&mut Sink, format_args!("{:?}", cell));
        assert!(cell.get() == value);
    }
}

// Verification build only (`verus_keep_ghost`): the same three methods over a
// vstd `PCell<usize>`, each taking the ghost ledger (or, for `new`, the
// opening slots) as an extra parameter, so that every read and write needs
// the tracked permission of the word. Correspondence: the real-build `new`,
// `get` and `set` above are proved by actual-Rust Kani over every `usize`
// (module `proofs`) to meet the clauses of the specifications below;
// scripts/ledger_cell_spec.py pins both sides.
#[cfg(verus_keep_ghost)]
use super::ledger_ghost::{LedgerGhost, LedgerOpening};
#[cfg(verus_keep_ghost)]
use vstd::cell::pcell::PCell;
#[cfg(verus_keep_ghost)]
use vstd::prelude::*;
#[cfg(verus_keep_ghost)]
verus! {
pub(super) struct LedgerCell(PCell<usize>);
impl LedgerCell {
    pub(super) closed spec fn id(&self) -> vstd::cell::CellId { self.0.id() }
    pub(super) const fn new(value: usize, opening: &mut Tracked<LedgerOpening>) -> (r: Self)
        requires old(opening)@.second.is_none(),
        ensures final(opening)@.added(old(opening)@, r.id(), value),
    {
        let (cell, Tracked(perm)) = PCell::new(value);
        proof { opening.borrow_mut().add(perm); }
        Self(cell)
    }
    pub(super) fn get(&self, g: &Tracked<LedgerGhost>) -> (r: usize)
        requires g@.word(self.id()),
        ensures r == g@.value_of(self.id()),
    {
        let tracked perm = g.borrow().words.tracked_borrow(self.id());
        *self.0.borrow(Tracked(perm))
    }
    pub(super) fn set(&self, value: usize, g: &mut Tracked<LedgerGhost>)
        requires old(g)@.word(self.id()),
        ensures final(g)@.updated(old(g)@, self.id(), value),
    {
        let tracked mut perm = g.borrow_mut().words.tracked_remove(self.id());
        let _ = self.0.replace(Tracked(&mut perm), value);
        proof {
            g.borrow_mut().words.tracked_insert(self.id(), perm);
            assert(g@.words =~= old(g)@.words.insert(self.id(), g@.words[self.id()]));
        }
    }
}
}
#[cfg(verus_keep_ghost)]
impl fmt::Debug for LedgerCell {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("LedgerCell")
    }
}
