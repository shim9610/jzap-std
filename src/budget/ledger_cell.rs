//! One word of the local ledger. In every build this is exactly a
//! `Cell<usize>`: `new`, `get` and `set` forward to it, and `Debug` prints the
//! inner `Cell`. It is a crate type so that the verification build can attach
//! a permission to `get` and `set`.
use core::cell::Cell;
use core::fmt;

#[repr(transparent)]
pub(super) struct LedgerCell(Cell<usize>);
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
impl fmt::Debug for LedgerCell {
    #[inline]
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        fmt::Debug::fmt(&self.0, f)
    }
}
