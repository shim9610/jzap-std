//! Borrowed ledgers and explicit fallible ownership of allocation budgets.
use crate::Error;
use crate::budget_numeric;
mod ledger_cell;
use ledger_cell::LedgerCell;
#[cfg(all(kani, jzap_loop_contracts))]
#[path = "budget_proofs.rs"]
mod panic_proofs;
/*@
// ---------------------------------------------------------------- the ledger words
// Ghost declarations of src/budget/ledger_cell.rs that the lemmas below call,
// placed here because VeriFast 26.10 lets a lemma call only preceding lemmas.
// Function names are relative to this module. The value of a ledger word w is
// the value of its inner Cell, std::cell::Cell_value(w.0) (the trusted overlay's
// Cell_value).
// A shared reference to a ledger word needs no initialization beyond that of
// its Cell (the trusted overlay's init_ref_Cell).
lem ledger_cell::init_ref_LedgerCell(p: *budget::ledger_cell::LedgerCell)
    req ref_init_perm(p, ?x);
    ens ref_initialized(p);
{
    ledger_cell::open_ref_init_perm_LedgerCell(p);
    std::cell::init_ref_Cell(&(*p).0);
    ledger_cell::close_ref_initialized_LedgerCell(p, 1);
}
@*/
#[derive(Debug)]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct MemoryBudget {
    limit: usize,
    occupied: LedgerCell,
    available: LedgerCell,
}
/*@
// ---------------------------------------------------------------- byte fractions
// VeriFast's Rust ghost language has no int-to-real conversion. bits_real(x, f) is the
// exact real value of the low f bits of x, defined by its binary expansion; with
// f = 64 it is the real value of every usize. All lemmas below are proved here.

fix bits_real(x: i32, f: nat) -> real {
    match f {
        zero => 0,
        succ(g) => if x % 2 == 0 { 2 * bits_real(x / 2, g) } else { 2 * bits_real(x / 2, g) + 1 }
    }
}
fix pow2(f: nat) -> i32 { match f { zero => 1, succ(g) => 2 * pow2(g) } }
fix pow2_real(f: nat) -> real { match f { zero => 1, succ(g) => 2 * pow2_real(g) } }
fix word_bits() -> nat { succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(succ(zero)))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))))) }

// The share of a ledger ghost cell that stands for `n` bytes. `w` is a 64-bit word
// width (word(w)); it is kept symbolic so that VeriFast does not unfold bits_real.
fix byte_frac(w: nat, n: i32) -> real { bits_real(n, w) / 18446744073709551616 }
fix word(w: nat) -> bool { pow2(w) == usize::MAX + 1 && pow2_real(w) == 18446744073709551616 }

lem bits_real_zero(f: nat)
    req true;
    ens bits_real(0, f) == 0;
{
    match f { zero => {} succ(g) => { bits_real_zero(g); } }
}

lem bits_real_add(a: i32, b: i32, c: i32, f: nat)
    req 0 <= a &*& 0 <= b &*& 0 <= c &*& c <= 1 &*& a + b + c < pow2(f);
    ens if c == 0 { bits_real(a + b + c, f) == bits_real(a, f) + bits_real(b, f) } else { bits_real(a + b + c, f) == bits_real(a, f) + bits_real(b, f) + 1 };
{
    match f {
        zero => { bits_real_zero(zero); }
        succ(g) => {
            div_rem_nonneg(a, 2);
            div_rem_nonneg(b, 2);
            if a % 2 < 1 {
                if b % 2 < 1 {
                    if c < 1 {
                        div_rem_nonneg_unique(a + b + c, 2, a / 2 + b / 2 + 0, 0); bits_real_add(a / 2, b / 2, 0, g);
                    } else {
                        div_rem_nonneg_unique(a + b + c, 2, a / 2 + b / 2 + 0, 1); bits_real_add(a / 2, b / 2, 0, g);
                    }
                } else {
                    if c < 1 {
                        div_rem_nonneg_unique(a + b + c, 2, a / 2 + b / 2 + 0, 1); bits_real_add(a / 2, b / 2, 0, g);
                    } else {
                        div_rem_nonneg_unique(a + b + c, 2, a / 2 + b / 2 + 1, 0); bits_real_add(a / 2, b / 2, 1, g);
                    }
                }
            } else {
                if b % 2 < 1 {
                    if c < 1 {
                        div_rem_nonneg_unique(a + b + c, 2, a / 2 + b / 2 + 0, 1); bits_real_add(a / 2, b / 2, 0, g);
                    } else {
                        div_rem_nonneg_unique(a + b + c, 2, a / 2 + b / 2 + 1, 0); bits_real_add(a / 2, b / 2, 1, g);
                    }
                } else {
                    if c < 1 {
                        div_rem_nonneg_unique(a + b + c, 2, a / 2 + b / 2 + 1, 0); bits_real_add(a / 2, b / 2, 1, g);
                    } else {
                        div_rem_nonneg_unique(a + b + c, 2, a / 2 + b / 2 + 1, 1); bits_real_add(a / 2, b / 2, 1, g);
                    }
                }
            }
        }
    }
}

lem bits_real_pos(x: i32, f: nat)
    req 1 <= x &*& x < pow2(f);
    ens 1 <= bits_real(x, f);
{
    match f {
        zero => {}
        succ(g) => {
            div_rem_nonneg(x, 2);
            if x / 2 < 1 { bits_real_zero(g); } else { bits_real_pos(x / 2, g); }
        }
    }
}

lem bits_real_below(x: i32, f: nat)
    req 0 <= x &*& x < pow2(f);
    ens bits_real(x, f) + 1 <= pow2_real(f);
{
    match f {
        zero => { bits_real_zero(zero); }
        succ(g) => { div_rem_nonneg(x, 2); bits_real_below(x / 2, g); }
    }
}

lem word_bits_pow2()
    req true;
    ens pow2(word_bits()) == usize::MAX + 1 &*& pow2_real(word_bits()) == 18446744073709551616;
{
}

// A symbolic 64-bit word width (the result is opaque to callers).
lem new_word() -> nat
    req true;
    ens word(result) == true;
{
    word_bits_pow2();
    return word_bits();
}

// byte_frac(a + b) == byte_frac(a) + byte_frac(b) for a usize sum.
lem byte_frac_add(w: nat, a: i32, b: i32)
    req word(w) == true &*& 0 <= a &*& 0 <= b &*& a + b <= usize::MAX;
    ens byte_frac(w, a + b) == byte_frac(w, a) + byte_frac(w, b);
{
    bits_real_add(a, b, 0, w);
}

lem byte_frac_zero(w: nat)
    req true;
    ens byte_frac(w, 0) == 0;
{
    bits_real_zero(w);
}

// 0 < byte_frac(n) for 1 <= n, and byte_frac(n) < 1 for every usize n.
lem byte_frac_bounds(w: nat, n: i32)
    req word(w) == true &*& 0 <= n &*& n <= usize::MAX;
    ens 0 <= byte_frac(w, n) &*& byte_frac(w, n) < 1 &*& if 1 <= n { 0 < byte_frac(w, n) } else { byte_frac(w, n) == 0 };
{
    bits_real_below(n, w);
    if 1 <= n { bits_real_pos(n, w); } else { bits_real_zero(w); }
}

// byte_frac(a) <= byte_frac(b) only if a <= b.
lem byte_frac_le(w: nat, a: i32, b: i32)
    req word(w) == true &*& 0 <= a &*& a <= usize::MAX &*& 0 <= b &*& b <= usize::MAX &*& byte_frac(w, a) <= byte_frac(w, b);
    ens a <= b;
{
    if b < a {
        byte_frac_add(w, b, a - b);
        byte_frac_bounds(w, a - b);
    }
}

// ---------------------------------------------------------------- the ledger
// Ghost cells gr and gc of one ledger. Every reservation token of n bytes holds
// [byte_frac(n)] of gr, every charge token of n bytes [byte_frac(n)] of gc, and the
// ledger holds the rest. Since a ghost cell's fractions sum to at most 1, the tokens
// outside the ledger sum to exactly `limit - occupied - available` (reserved) and
// `occupied` (charged) bytes, counting tokens that were leaked.

pred MemoryBudget_ledger(limit: usize, occupied: usize, available: usize, gr: i32, gc: i32, w: nat) =
    0 <= occupied &*& 0 <= available &*& occupied + available <= limit &*& limit <= usize::MAX &*& word(w) == true &*&
    [1 - byte_frac(w, limit - occupied - available)]ghost_cell::<nat>(gr, w) &*&
    [1 - byte_frac(w, occupied)]ghost_cell::<nat>(gc, w);

pred reservation_token(gr: i32, w: nat, bytes: usize) =
    if bytes == 0 { true } else { [byte_frac(w, bytes)]ghost_cell::<nat>(gr, w) };

pred charge_token(gc: i32, w: nat, bytes: usize) =
    if bytes == 0 { true } else { [byte_frac(w, bytes)]ghost_cell::<nat>(gc, w) };

// Take n bytes out of a ledger fraction for `total` bytes held by tokens.
lem token_split(g: i32, w: nat, total: i32, n: i32)
    req [1 - byte_frac(w, total)]ghost_cell::<nat>(g, w) &*& word(w) == true &*& 0 <= total &*& 0 <= n &*& total + n <= usize::MAX;
    ens [1 - byte_frac(w, total + n)]ghost_cell::<nat>(g, w) &*& reservation_token(g, w, n);
{
    byte_frac_add(w, total, n);
    byte_frac_bounds(w, total + n);
    byte_frac_bounds(w, n);
    close reservation_token(g, w, n);
}

// Return a token of n bytes to the ledger fraction for `total` bytes: n <= total.
lem token_merge(g: i32, w: nat, total: i32, n: i32)
    req [1 - byte_frac(w, total)]ghost_cell::<nat>(g, w) &*& reservation_token(g, w, n) &*& word(w) == true &*& 0 <= total &*& total <= usize::MAX &*& 0 <= n &*& n <= usize::MAX;
    ens [1 - byte_frac(w, total - n)]ghost_cell::<nat>(g, w) &*& n <= total;
{
    open reservation_token(g, w, n);
    byte_frac_bounds(w, total);
    if n == 0 {
        byte_frac_zero(w);
    } else {
        ghost_cell_fraction_info::<nat>(g);
        byte_frac_le(w, n, total);
        byte_frac_add(w, total - n, n);
    }
}

// Charge tokens are reservation tokens of the charge cell.
lem charge_of_token(g: i32, w: nat, n: i32)
    req reservation_token(g, w, n);
    ens charge_token(g, w, n);
{
    open reservation_token(g, w, n);
    close charge_token(g, w, n);
}

lem token_of_charge(g: i32, w: nat, n: i32)
    req charge_token(g, w, n);
    ens reservation_token(g, w, n);
{
    open charge_token(g, w, n);
    close reservation_token(g, w, n);
}

// Conservation, for any two charge tokens of one ledger: together they hold at most the
// occupied bytes (the same argument applies to any number of tokens and to reservations).
lem charges_within_occupied(limit: usize, o: i32, a: i32, gr: i32, gc: i32, w: nat, n1: i32, n2: i32)
    req MemoryBudget_ledger(limit, o, a, gr, gc, w) &*& charge_token(gc, w, n1) &*& charge_token(gc, w, n2) &*& 0 <= n1 &*& n1 <= usize::MAX &*& 0 <= n2 &*& n2 <= usize::MAX;
    ens MemoryBudget_ledger(limit, o, a, gr, gc, w) &*& charge_token(gc, w, n1) &*& charge_token(gc, w, n2) &*& n1 + n2 <= o;
{
    open MemoryBudget_ledger(limit, o, a, gr, gc, w);
    token_of_charge(gc, w, n1);
    token_of_charge(gc, w, n2);
    token_merge(gc, w, o, n1);
    token_merge(gc, w, o - n1, n2);
    token_split(gc, w, o - n1 - n2, n2);
    token_split(gc, w, o - n1, n1);
    charge_of_token(gc, w, n1);
    charge_of_token(gc, w, n2);
    close MemoryBudget_ledger(limit, o, a, gr, gc, w);
}

pred_ctor MemoryBudget_cells(l: *MemoryBudget, limit: usize, gr: i32, gc: i32, w: nat)() =
    (*l).occupied |-> ?oc &*& (*l).available |-> ?av &*&
    MemoryBudget_ledger(limit, std::cell::Cell_value(oc.0), std::cell::Cell_value(av.0), gr, gc, w);

pred_ctor MemoryBudget_ro(l: *MemoryBudget, limit: usize)(;) =
    (*l).limit |-> limit &*& struct_MemoryBudget_padding(l);

pred <MemoryBudget>.own(t, b) =
    0 <= std::cell::Cell_value(b.occupied.0) &*& 0 <= std::cell::Cell_value(b.available.0) &*&
    std::cell::Cell_value(b.occupied.0) + std::cell::Cell_value(b.available.0) <= b.limit;

// The shared ledger of l for k: limit and padding read-only at l, the two cells and the
// ghost ledger as a non-atomic borrow at the place the reference was derived from.
pred MemoryBudget_shared(k: lifetime_t, t: thread_id_t, l: *MemoryBudget, limit: usize, gr: i32, gc: i32, w: nat) =
    [_]frac_borrow(k, MemoryBudget_ro(l, limit)) &*&
    [_]nonatomic_borrow(k, t, MaskNshrSingle(ref_origin(l)), MemoryBudget_cells(ref_origin(l), limit, gr, gc, w));

pred <MemoryBudget>.share(k, t, l) = [_]MemoryBudget_shared(k, t, l, ?limit, ?gr, ?gc, ?w);

lem MemoryBudget_drop()
    req MemoryBudget_own(?t, ?b);
    ens <budget::ledger_cell::LedgerCell>.own(t, b.occupied) &*& <budget::ledger_cell::LedgerCell>.own(t, b.available);
{
    open MemoryBudget_own(t, b);
    close <budget::ledger_cell::LedgerCell>.own(t, b.occupied);
    close <budget::ledger_cell::LedgerCell>.own(t, b.available);
}

lem MemoryBudget_share_mono(k: lifetime_t, k1: lifetime_t, t: thread_id_t, l: *MemoryBudget)
    req lifetime_inclusion(k1, k) == true &*& [_]MemoryBudget_share(k, t, l);
    ens [_]MemoryBudget_share(k1, t, l);
{
    open MemoryBudget_share(k, t, l);
    open MemoryBudget_shared(k, t, l, ?limit, ?gr, ?gc, ?w);
    frac_borrow_mono(k, k1, MemoryBudget_ro(l, limit));
    nonatomic_borrow_mono(k, k1, t, MaskNshrSingle(ref_origin(l)), MemoryBudget_cells(ref_origin(l), limit, gr, gc, w));
    close MemoryBudget_shared(k1, t, l, limit, gr, gc, w);
    leak MemoryBudget_shared(k1, t, l, limit, gr, gc, w);
    close MemoryBudget_share(k1, t, l);
    leak MemoryBudget_share(k1, t, l);
}

lem MemoryBudget_share_full(k: lifetime_t, t: thread_id_t, l: *MemoryBudget)
    req atomic_mask(MaskTop) &*& full_borrow(k, MemoryBudget_full_borrow_content(t, l)) &*& [?q]lifetime_token(k) &*& ref_origin(l) == l;
    ens atomic_mask(MaskTop) &*& [_]MemoryBudget_share(k, t, l) &*& [q]lifetime_token(k);
{
    let klong = open_full_borrow_strong_m(k, MemoryBudget_full_borrow_content(t, l), q);
    open MemoryBudget_full_borrow_content(t, l)();
    open MemoryBudget_limit(l, ?limit);
    open MemoryBudget_occupied(l, ?oc);
    open MemoryBudget_available(l, ?av);
    open MemoryBudget_own(t, _);
    let o = std::cell::Cell_value(oc.0);
    let a = std::cell::Cell_value(av.0);
    let w = new_word();
    let gr = create_ghost_cell::<nat>(w);
    let gc = create_ghost_cell::<nat>(w);
    byte_frac_bounds(w, limit - o - a);
    byte_frac_bounds(w, o);
    // Bytes reserved or charged before the ledger was shared: one leaked token each.
    close reservation_token(gr, w, limit - o - a);
    leak reservation_token(gr, w, limit - o - a);
    close charge_token(gc, w, o);
    leak charge_token(gc, w, o);
    close MemoryBudget_ledger(limit, o, a, gr, gc, w);
    close MemoryBudget_cells(l, limit, gr, gc, w)();
    close MemoryBudget_ro(l, limit)();
    close sep(MemoryBudget_ro(l, limit), MemoryBudget_cells(l, limit, gr, gc, w))();
    {
        pred Ctx() = true;
        produce_lem_ptr_chunk full_borrow_convert_strong(Ctx, sep(MemoryBudget_ro(l, limit), MemoryBudget_cells(l, limit, gr, gc, w)), klong, MemoryBudget_full_borrow_content(t, l))() {
            open Ctx();
            open sep(MemoryBudget_ro(l, limit), MemoryBudget_cells(l, limit, gr, gc, w))();
            open MemoryBudget_ro(l, limit)();
            open MemoryBudget_cells(l, limit, gr, gc, w)();
            assert (*l).occupied |-> ?oc1 &*& (*l).available |-> ?av1;
            open MemoryBudget_ledger(limit, _, _, gr, gc, w);
            leak [_]ghost_cell::<nat>(gr, _) &*& [_]ghost_cell::<nat>(gc, _);
            close MemoryBudget_limit(l, limit);
            close MemoryBudget_occupied(l, oc1);
            close MemoryBudget_available(l, av1);
            close MemoryBudget_own(t, MemoryBudget { limit, occupied: oc1, available: av1 });
            close MemoryBudget_full_borrow_content(t, l)();
        } {
            close Ctx();
            close_full_borrow_strong_m(klong, MemoryBudget_full_borrow_content(t, l), sep(MemoryBudget_ro(l, limit), MemoryBudget_cells(l, limit, gr, gc, w)));
            full_borrow_mono(klong, k, sep(MemoryBudget_ro(l, limit), MemoryBudget_cells(l, limit, gr, gc, w)));
        }
    }
    full_borrow_split_m(k, MemoryBudget_ro(l, limit), MemoryBudget_cells(l, limit, gr, gc, w));
    full_borrow_into_frac_m(k, MemoryBudget_ro(l, limit));
    full_borrow_into_nonatomic_borrow_m(k, t, MaskNshrSingle(l), MemoryBudget_cells(l, limit, gr, gc, w));
    close MemoryBudget_shared(k, t, l, limit, gr, gc, w);
    leak MemoryBudget_shared(k, t, l, limit, gr, gc, w);
    close MemoryBudget_share(k, t, l);
    leak MemoryBudget_share(k, t, l);
}

lem init_ref_MemoryBudget(p: *MemoryBudget)
    req atomic_mask(Nlft) &*& ref_init_perm(p, ?x) &*& [_]MemoryBudget_share(?k, ?t, x) &*& [?q]lifetime_token(k);
    ens atomic_mask(Nlft) &*& [q]lifetime_token(k) &*& [_]MemoryBudget_share(k, t, p) &*& [_]frac_borrow(k, ref_initialized_(p));
{
    open MemoryBudget_share(k, t, x);
    open MemoryBudget_shared(k, t, x, ?limit, ?gr, ?gc, ?w);
    open_ref_init_perm_MemoryBudget(p);
    // The two Cell fields: a shared reference to a Cell needs no initialization.
    ledger_cell::init_ref_LedgerCell(&(*p).occupied);
    ledger_cell::init_ref_LedgerCell(&(*p).available);
    // The read-only part (limit and padding) is re-borrowed at p, as in VeriFast's Pair example.
    {
        let k1 = open_frac_borrow_strong_m(k, MemoryBudget_ro(x, limit), q);
        open [?fr]MemoryBudget_ro(x, limit)();
        init_ref_padding_MemoryBudget(p, 1/2);
        std::num::init_ref_usize(&(*p).limit, 1/2);
        {
            pred Ctx() = ref_padding_end_token(p, x, fr/2) &*& [fr/2]struct_MemoryBudget_padding(x) &*& ref_end_token(&(*p).limit, &(*x).limit, fr/2) &*& [fr/2]((*x).limit |-> limit);
            produce_lem_ptr_chunk frac_borrow_convert_strong(Ctx, sep(scaledp(fr/2, MemoryBudget_ro(p, limit)), sep(ref_padding_initialized_(p), ref_initialized_(&(*p).limit))), k1, fr, MemoryBudget_ro(x, limit))() {
                open Ctx();
                open sep(scaledp(fr/2, MemoryBudget_ro(p, limit)), sep(ref_padding_initialized_(p), ref_initialized_(&(*p).limit)))();
                open scaledp(fr/2, MemoryBudget_ro(p, limit))();
                open MemoryBudget_ro(p, limit)();
                open sep(ref_padding_initialized_(p), ref_initialized_(&(*p).limit))();
                open ref_padding_initialized_::<MemoryBudget>(p)();
                open ref_initialized_::<usize>(&(*p).limit)();
                end_ref_padding_MemoryBudget(p);
                std::num::end_ref_usize(&(*p).limit);
                close [fr]MemoryBudget_ro(x, limit)();
            } {
                close Ctx();
                close [fr/2]MemoryBudget_ro(p, limit)();
                close scaledp(fr/2, MemoryBudget_ro(p, limit))();
                close ref_padding_initialized_::<MemoryBudget>(p)();
                close ref_initialized_::<usize>(&(*p).limit)();
                close sep(ref_padding_initialized_(p), ref_initialized_(&(*p).limit))();
                close sep(scaledp(fr/2, MemoryBudget_ro(p, limit)), sep(ref_padding_initialized_(p), ref_initialized_(&(*p).limit)))();
                close_frac_borrow_strong_m();
            }
        }
        full_borrow_mono(k1, k, sep(scaledp(fr/2, MemoryBudget_ro(p, limit)), sep(ref_padding_initialized_(p), ref_initialized_(&(*p).limit))));
        full_borrow_split_m(k, scaledp(fr/2, MemoryBudget_ro(p, limit)), sep(ref_padding_initialized_(p), ref_initialized_(&(*p).limit)));
        full_borrow_split_m(k, ref_padding_initialized_(p), ref_initialized_(&(*p).limit));
        full_borrow_into_frac_m(k, scaledp(fr/2, MemoryBudget_ro(p, limit)));
        full_borrow_into_frac_m(k, ref_padding_initialized_(p));
        full_borrow_into_frac_m(k, ref_initialized_(&(*p).limit));
        frac_borrow_implies_scaled(k, fr/2, MemoryBudget_ro(p, limit));
    }
    close MemoryBudget_shared(k, t, p, limit, gr, gc, w);
    leak MemoryBudget_shared(k, t, p, limit, gr, gc, w);
    close MemoryBudget_share(k, t, p);
    leak MemoryBudget_share(k, t, p);
    // The Cell fields' initialization tokens, as fractured borrows.
    close ref_initialized_::<budget::ledger_cell::LedgerCell>(&(*p).occupied)();
    borrow_m(k, ref_initialized_(&(*p).occupied));
    full_borrow_into_frac_m(k, ref_initialized_(&(*p).occupied));
    close ref_initialized_::<budget::ledger_cell::LedgerCell>(&(*p).available)();
    borrow_m(k, ref_initialized_(&(*p).available));
    full_borrow_into_frac_m(k, ref_initialized_(&(*p).available));
    leak borrow_end_token(k, ref_initialized_(&(*p).occupied)) &*& borrow_end_token(k, ref_initialized_(&(*p).available));
    frac_borrow_sep(k, ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available));
    frac_borrow_sep(k, ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available)));
    frac_borrow_sep(k, ref_padding_initialized_(p), sep_(ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available))));
    produce_lem_ptr_chunk implies_frac(sep_(ref_padding_initialized_(p), sep_(ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available)))), ref_initialized_(p))() {
        open [?f]sep_(ref_padding_initialized_(p), sep_(ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available))))();
        open ref_padding_initialized_::<MemoryBudget>(p)();
        open [f]sep_(ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available)))();
        open [f]sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available))();
        open ref_initialized_::<usize>(&(*p).limit)();
        open ref_initialized_::<budget::ledger_cell::LedgerCell>(&(*p).occupied)();
        open ref_initialized_::<budget::ledger_cell::LedgerCell>(&(*p).available)();
        close_ref_initialized_MemoryBudget(p);
        close [f]ref_initialized_::<MemoryBudget>(p)();
    } {
        produce_lem_ptr_chunk implies_frac(ref_initialized_(p), sep_(ref_padding_initialized_(p), sep_(ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available)))))() {
            open [?f]ref_initialized_::<MemoryBudget>(p)();
            open_ref_initialized_MemoryBudget(p);
            close [f]ref_padding_initialized_::<MemoryBudget>(p)();
            close [f]ref_initialized_::<usize>(&(*p).limit)();
            close [f]ref_initialized_::<budget::ledger_cell::LedgerCell>(&(*p).occupied)();
            close [f]ref_initialized_::<budget::ledger_cell::LedgerCell>(&(*p).available)();
            close [f]sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available))();
            close [f]sep_(ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available)))();
            close [f]sep_(ref_padding_initialized_(p), sep_(ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available))))();
        } {
            frac_borrow_implies(k, sep_(ref_padding_initialized_(p), sep_(ref_initialized_(&(*p).limit), sep_(ref_initialized_(&(*p).occupied), ref_initialized_(&(*p).available)))), ref_initialized_(p));
        }
    }
}

// A reservation (charge) is valid for 'a in the ledger reached through its budget pointer.
// The non-atomic borrow of a ledger's cells, reached through any reference derived from it.
pred MemoryBudget_cells_borrow(k: lifetime_t, t: thread_id_t, budget: *MemoryBudget, limit: usize, gr: i32, gc: i32, w: nat) =
    [_]MemoryBudget_shared(k, t, budget, limit, gr, gc, w);

pred Reservation_valid(k: lifetime_t, t: thread_id_t, budget: *MemoryBudget, bytes: usize) =
    0 <= bytes &*& bytes <= usize::MAX &*& [_]frac_borrow(k, ref_initialized_(budget)) &*&
    [_]MemoryBudget_cells_borrow(k, t, budget, ?limit, ?gr, ?gc, ?w) &*& reservation_token(gr, w, bytes);
pred<'a> <Reservation<'a>>.own(t, r) = Reservation_valid('a, t, r.budget, r.bytes);

pred Charge_valid(k: lifetime_t, t: thread_id_t, budget: *MemoryBudget, bytes: usize) =
    0 <= bytes &*& bytes <= usize::MAX &*& [_]frac_borrow(k, ref_initialized_(budget)) &*&
    [_]MemoryBudget_cells_borrow(k, t, budget, ?limit, ?gr, ?gc, ?w) &*& charge_token(gc, w, bytes);
pred<'a> <Charge<'a>>.own(t, c) = Charge_valid('a, t, c.budget, c.bytes);

lem MemoryBudget_cells_borrow_mono(k: lifetime_t, k1: lifetime_t, t: thread_id_t, b: *MemoryBudget, limit: usize, gr: i32, gc: i32, w: nat)
    req [_]MemoryBudget_cells_borrow(k, t, b, limit, gr, gc, w) &*& lifetime_inclusion(k1, k) == true;
    ens [_]MemoryBudget_cells_borrow(k1, t, b, limit, gr, gc, w);
{
    open MemoryBudget_cells_borrow(k, t, b, limit, gr, gc, w);
    open MemoryBudget_shared(k, t, b, limit, gr, gc, w);
    frac_borrow_mono(k, k1, MemoryBudget_ro(b, limit));
    nonatomic_borrow_mono(k, k1, t, MaskNshrSingle(ref_origin(b)), MemoryBudget_cells(ref_origin(b), limit, gr, gc, w));
    close MemoryBudget_shared(k1, t, b, limit, gr, gc, w);
    leak MemoryBudget_shared(k1, t, b, limit, gr, gc, w);
    close MemoryBudget_cells_borrow(k1, t, b, limit, gr, gc, w);
    leak MemoryBudget_cells_borrow(k1, t, b, limit, gr, gc, w);
}

lem Reservation_own_mono<'a0, 'a1>()
    req Reservation_own::<'a0>(?t, ?v) &*& lifetime_inclusion('a1, 'a0) == true;
    ens Reservation_own::<'a1>(t, Reservation::<'a1> { budget: v.budget, bytes: upcast(v.bytes) });
{
    open Reservation_own::<'a0>(t, v);
    open Reservation_valid('a0, t, v.budget, v.bytes);
    assert [_]MemoryBudget_cells_borrow('a0, t, v.budget, ?limit, ?gr, ?gc, ?w);
    MemoryBudget_cells_borrow_mono('a0, 'a1, t, v.budget, limit, gr, gc, w);
    frac_borrow_mono('a0, 'a1, ref_initialized_(v.budget));
    upcast_usize(v.bytes);
    close Reservation_valid('a1, t, v.budget, upcast(v.bytes));
    close Reservation_own::<'a1>(t, Reservation::<'a1> { budget: v.budget, bytes: upcast(v.bytes) });
}

lem Charge_own_mono<'a0, 'a1>()
    req Charge_own::<'a0>(?t, ?v) &*& lifetime_inclusion('a1, 'a0) == true;
    ens Charge_own::<'a1>(t, Charge::<'a1> { budget: v.budget, bytes: upcast(v.bytes) });
{
    open Charge_own::<'a0>(t, v);
    open Charge_valid('a0, t, v.budget, v.bytes);
    assert [_]MemoryBudget_cells_borrow('a0, t, v.budget, ?limit, ?gr, ?gc, ?w);
    MemoryBudget_cells_borrow_mono('a0, 'a1, t, v.budget, limit, gr, gc, w);
    frac_borrow_mono('a0, 'a1, ref_initialized_(v.budget));
    upcast_usize(v.bytes);
    close Charge_valid('a1, t, v.budget, upcast(v.bytes));
    close Charge_own::<'a1>(t, Charge::<'a1> { budget: v.budget, bytes: upcast(v.bytes) });
}
@*/
#[cfg_attr(verus_keep_ghost, verus_verify)]
impl MemoryBudget {
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires old(opening)@.empty(),
        ensures r.fresh(final(opening)@), r.spec_limit() == limit,
    ))]
    pub const fn new(
        limit: usize,
        #[cfg(verus_keep_ghost)] opening: &mut Tracked<LedgerOpening>,
    ) -> Self
    //@ req true;
    //@ ens result.limit == limit &*& std::cell::Cell_value(result.occupied.0) == 0 &*& std::cell::Cell_value(result.available.0) == limit;
    //@ on_unwind_ens false;
    //@ safety_proof { let outcome = call(); match outcome { returning(r) => { close <MemoryBudget>.own(_t, r); } unwinding => {} } }
    {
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
    pub const fn limit(&self) -> usize
    //@ req [?f](*self).limit |-> ?limit;
    //@ ens [f](*self).limit |-> limit &*& result == limit;
    //@ on_unwind_ens false;
    /*@
    safety_proof {
        open MemoryBudget_share(?k, _t, self);
        open MemoryBudget_shared(k, _t, self, ?limit, ?gr, ?gc, ?w);
        assert [?q]lifetime_token(k);
        let f = open_frac_borrow(k, MemoryBudget_ro(self, limit), q);
        open [f]MemoryBudget_ro(self, limit)();
        call();
        close [f]MemoryBudget_ro(self, limit)();
        close_frac_borrow(f, MemoryBudget_ro(self, limit));
    }
    @*/
    {
        self.limit
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(g@),
        ensures r as nat == g@.charged_sum(),
    ))]
    pub fn occupied(&self, #[cfg(verus_keep_ghost)] g: &Tracked<LedgerGhost>) -> usize
    //@ req [?f](*ref_origin(self)).occupied |-> ?c;
    //@ ens [f](*ref_origin(self)).occupied |-> c &*& result == std::cell::Cell_value(c.0);
    //@ on_unwind_ens false;
    /*@
    safety_proof {
        open MemoryBudget_share(?k, _t, self);
        open MemoryBudget_shared(k, _t, self, ?limit, ?gr, ?gc, ?w);
        open thread_token(_t);
        thread_token_split(_t, MaskTop, MaskNshrSingle(ref_origin(self)));
        assert [?q]lifetime_token(k);
        open_nonatomic_borrow(k, _t, MaskNshrSingle(ref_origin(self)), q);
        open MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        let r = call();
        close MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        close_nonatomic_borrow();
        thread_token_merge(_t, mask_diff(MaskTop, MaskNshrSingle(ref_origin(self))), MaskNshrSingle(ref_origin(self)));
        close thread_token(_t);
    }
    @*/
    {
        //@ points_to_limits(&(*ref_origin(self)).occupied);
        //@ let p = precreate_ref(&(*self).occupied);
        //@ ledger_cell::init_ref_LedgerCell(p);
        //@ leak ref_initialized(p);
        unsafe {
            self.occupied.get(
                #[cfg(verus_keep_ghost)]
                g,
            )
        }
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(g@),
        ensures r as nat == g@.reserved_sum(),
    ))]
    pub fn reserved(&self, #[cfg(verus_keep_ghost)] g: &Tracked<LedgerGhost>) -> usize
    /*@
    req [?f](*self).limit |-> ?limit &*& [?fo](*ref_origin(self)).occupied |-> ?oc &*& [?fa](*ref_origin(self)).available |-> ?av;
    @*/
    /*@
    ens [f](*self).limit |-> limit &*& [fo](*ref_origin(self)).occupied |-> oc &*& [fa](*ref_origin(self)).available |-> av &*&
        if std::cell::Cell_value(oc.0) + std::cell::Cell_value(av.0) <= limit {
            result == limit - std::cell::Cell_value(av.0) - std::cell::Cell_value(oc.0)
        } else { true };
    @*/
    //@ on_unwind_ens false;
    /*@
    safety_proof {
        open MemoryBudget_share(?k, _t, self);
        open MemoryBudget_shared(k, _t, self, ?limit, ?gr, ?gc, ?w);
        assert [?q]lifetime_token(k);
        let f = open_frac_borrow(k, MemoryBudget_ro(self, limit), q/2);
        open [f]MemoryBudget_ro(self, limit)();
        open thread_token(_t);
        thread_token_split(_t, MaskTop, MaskNshrSingle(ref_origin(self)));
        open_nonatomic_borrow(k, _t, MaskNshrSingle(ref_origin(self)), q/2);
        open MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        call();
        close MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        close_nonatomic_borrow();
        thread_token_merge(_t, mask_diff(MaskTop, MaskNshrSingle(ref_origin(self))), MaskNshrSingle(ref_origin(self)));
        close thread_token(_t);
        close [f]MemoryBudget_ro(self, limit)();
        close_frac_borrow(f, MemoryBudget_ro(self, limit));
    }
    @*/
    {
        // Invariant: occupied + available <= limit; the rest is reserved.
        //@ points_to_limits(&(*ref_origin(self)).available);
        //@ points_to_limits(&(*ref_origin(self)).occupied);
        //@ let pa = precreate_ref(&(*self).available);
        //@ ledger_cell::init_ref_LedgerCell(pa);
        //@ leak ref_initialized(pa);
        let available = unsafe {
            self.available.get(
                #[cfg(verus_keep_ghost)]
                g,
            )
        };
        //@ let po = precreate_ref(&(*self).occupied);
        //@ ledger_cell::init_ref_LedgerCell(po);
        //@ leak ref_initialized(po);
        budget_numeric::pending(
            self.limit,
            unsafe {
                self.occupied.get(
                    #[cfg(verus_keep_ghost)]
                    g,
                )
            },
            available,
        )
    }
    #[inline]
    #[cfg_attr(verus_keep_ghost, verus_spec(r =>
        requires self.wf(g@),
        ensures r == g@.available_value(),
    ))]
    pub fn available(&self, #[cfg(verus_keep_ghost)] g: &Tracked<LedgerGhost>) -> usize
    //@ req [?f](*ref_origin(self)).available |-> ?c;
    //@ ens [f](*ref_origin(self)).available |-> c &*& result == std::cell::Cell_value(c.0);
    //@ on_unwind_ens false;
    /*@
    safety_proof {
        open MemoryBudget_share(?k, _t, self);
        open MemoryBudget_shared(k, _t, self, ?limit, ?gr, ?gc, ?w);
        open thread_token(_t);
        thread_token_split(_t, MaskTop, MaskNshrSingle(ref_origin(self)));
        assert [?q]lifetime_token(k);
        open_nonatomic_borrow(k, _t, MaskNshrSingle(ref_origin(self)), q);
        open MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        let r = call();
        close MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        close_nonatomic_borrow();
        thread_token_merge(_t, mask_diff(MaskTop, MaskNshrSingle(ref_origin(self))), MaskNshrSingle(ref_origin(self)));
        close thread_token(_t);
    }
    @*/
    {
        //@ points_to_limits(&(*ref_origin(self)).available);
        //@ let p = precreate_ref(&(*self).available);
        //@ ledger_cell::init_ref_LedgerCell(p);
        //@ leak ref_initialized(p);
        unsafe {
            self.available.get(
                #[cfg(verus_keep_ghost)]
                g,
            )
        }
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
                    && final(g)@.reserved_sum() == old(g)@.reserved_sum() + bytes as nat,
                Err(_) => bytes > old(g)@.available_value() && final(g)@ == old(g)@
                    && final(token)@.is_none(),
            },
    ))]
    pub fn reserve<'a>(
        &'a self,
        bytes: usize,
        #[cfg(verus_keep_ghost)] g: &mut Tracked<LedgerGhost>,
        #[cfg(verus_keep_ghost)] token: &mut Tracked<Option<Token>>,
    ) -> Result<Reservation<'a>, Error>
    //@ req partial_thread_token(?t, ?m) &*& [_]frac_borrow(?k, ref_initialized_(self)) &*& [?q]lifetime_token(k) &*& (*ref_origin(self)).available |-> ?c;
    /*@
    ens partial_thread_token(t, m) &*& [q]lifetime_token(k) &*& match result {
        Result::Ok(r) => r.budget == self &*& r.bytes == bytes &*& bytes <= std::cell::Cell_value(c.0) &*&
            (*ref_origin(self)).available |-> ?c1 &*& std::cell::Cell_value(c1.0) == std::cell::Cell_value(c.0) - bytes,
        Result::Err(e) => (*ref_origin(self)).available |-> c &*& <error::Error>.own(t, e)
    };
    @*/
    //@ on_unwind_ens false;
    /*@
    safety_proof {
        assert [_]MemoryBudget_share(?k, _t, self);
        shared_ref_param_initialized::<MemoryBudget>(k, _t, self);
        open MemoryBudget_share(k, _t, self);
        open MemoryBudget_shared(k, _t, self, ?limit, ?gr, ?gc, ?w);
        open thread_token(_t);
        thread_token_split(_t, MaskTop, MaskNshrSingle(ref_origin(self)));
        assert [?q]lifetime_token(k);
        open_nonatomic_borrow(k, _t, MaskNshrSingle(ref_origin(self)), q/2);
        open MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        assert (*ref_origin(self)).occupied |-> ?oc &*& (*ref_origin(self)).available |-> ?av;
        open MemoryBudget_ledger(limit, std::cell::Cell_value(oc.0), std::cell::Cell_value(av.0), gr, gc, w);
        let outcome = call();
        match outcome { unwinding => {} returning(result) => {
        match result {
            Result::Ok(r) => {
                // available decreases by bytes; the reserved total grows by bytes.
                token_split(gr, w, limit - std::cell::Cell_value(oc.0) - std::cell::Cell_value(av.0), bytes);
                close MemoryBudget_ledger(limit, std::cell::Cell_value(oc.0), std::cell::Cell_value(av.0) - bytes, gr, gc, w);
                close MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
                close_nonatomic_borrow();
                close MemoryBudget_shared(k, _t, self, limit, gr, gc, w);
                leak MemoryBudget_shared(k, _t, self, limit, gr, gc, w);
                close MemoryBudget_cells_borrow(k, _t, self, limit, gr, gc, w);
                leak MemoryBudget_cells_borrow(k, _t, self, limit, gr, gc, w);
                close Reservation_valid(k, _t, self, bytes);
                close <Reservation<'a>>.own(_t, r);
            }
            Result::Err(e) => {
                close MemoryBudget_ledger(limit, std::cell::Cell_value(oc.0), std::cell::Cell_value(av.0), gr, gc, w);
                close MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
                close_nonatomic_borrow();
            }
        }
        thread_token_merge(_t, mask_diff(MaskTop, MaskNshrSingle(ref_origin(self))), MaskNshrSingle(ref_origin(self)));
        close thread_token(_t);
        close <std::result::Result<Reservation<'a>, error::Error>>.own(_t, result);
        } }
    }
    @*/
    {
        let available = budget_numeric::reserve(
            self.available(
                #[cfg(verus_keep_ghost)]
                g,
            ),
            bytes,
        )?;
        //@ points_to_limits(&(*ref_origin(self)).available);
        //@ let p = precreate_ref(&(*self).available);
        //@ ledger_cell::init_ref_LedgerCell(p);
        //@ leak ref_initialized(p);
        unsafe {
            self.available.set(
                available,
                #[cfg(verus_keep_ghost)]
                g,
            )
        };
        //@ close_points_to(&(*ref_origin(self)).available);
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
    pub(crate) unsafe fn release(
        &self,
        bytes: usize,
        #[cfg(verus_keep_ghost)] g: &mut Tracked<LedgerGhost>,
        #[cfg(verus_keep_ghost)] token: Tracked<Token>,
    )
    //@ req thread_token(?t) &*& Charge_valid(?k, t, self, bytes) &*& [?q]lifetime_token(k);
    //@ ens thread_token(t) &*& [q]lifetime_token(k);
    //@ on_unwind_ens false;
    {
        //@ open Charge_valid(k, t, self, bytes);
        //@ assert [_]MemoryBudget_cells_borrow(k, t, self, ?limit, ?gr, ?gc, ?w);
        //@ open MemoryBudget_cells_borrow(k, t, self, limit, gr, gc, w);
        //@ open MemoryBudget_shared(k, t, self, limit, gr, gc, w);
        //@ open thread_token(t);
        //@ thread_token_split(t, MaskTop, MaskNshrSingle(ref_origin(self)));
        //@ open_nonatomic_borrow(k, t, MaskNshrSingle(ref_origin(self)), q);
        //@ open MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        //@ assert (*ref_origin(self)).occupied |-> ?oc &*& (*ref_origin(self)).available |-> ?av;
        //@ let o = std::cell::Cell_value(oc.0);
        //@ let a = std::cell::Cell_value(av.0);
        //@ open MemoryBudget_ledger(limit, o, a, gr, gc, w);
        //@ points_to_limits(&(*ref_origin(self)).occupied);
        //@ points_to_limits(&(*ref_origin(self)).available);
        //@ token_of_charge(gc, w, bytes);
        //@ token_merge(gc, w, o, bytes);
        //@ let poccupied0 = precreate_ref(&(*self).occupied);
        //@ ledger_cell::init_ref_LedgerCell(poccupied0);
        //@ leak ref_initialized(poccupied0);
        //@ let poccupied1 = precreate_ref(&(*self).occupied);
        //@ ledger_cell::init_ref_LedgerCell(poccupied1);
        //@ leak ref_initialized(poccupied1);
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
        //@ close_points_to(&(*ref_origin(self)).occupied);
        //@ let pavailable0 = precreate_ref(&(*self).available);
        //@ ledger_cell::init_ref_LedgerCell(pavailable0);
        //@ leak ref_initialized(pavailable0);
        //@ let pavailable1 = precreate_ref(&(*self).available);
        //@ ledger_cell::init_ref_LedgerCell(pavailable1);
        //@ leak ref_initialized(pavailable1);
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
        //@ close_points_to(&(*ref_origin(self)).available);
        //@ close MemoryBudget_ledger(limit, o - bytes, a + bytes, gr, gc, w);
        //@ close MemoryBudget_cells(ref_origin(self), limit, gr, gc, w)();
        //@ close_nonatomic_borrow();
        //@ thread_token_merge(t, mask_diff(MaskTop, MaskNshrSingle(ref_origin(self))), MaskNshrSingle(ref_origin(self)));
        //@ close thread_token(t);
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
            final(g)@.pending@ == old(g)@.pending@.remove(token@.key()),
            final(g)@.charged_sum() == old(g)@.charged_sum() + self.spec_bytes() as nat,
            final(g)@.reserved_sum() + self.spec_bytes() as nat == old(g)@.reserved_sum(),
    ))]
    pub fn commit(
        self,
        #[cfg(verus_keep_ghost)] g: &mut Tracked<LedgerGhost>,
        #[cfg(verus_keep_ghost)] token: Tracked<Token>,
        #[cfg(verus_keep_ghost)] charge_token: &mut Tracked<Option<Token>>,
    ) -> Charge<'a>
    //@ req thread_token(?t) &*& [?q]lifetime_token('a) &*& <Reservation<'a>>.own(t, self);
    //@ ens thread_token(t) &*& [q]lifetime_token('a) &*& <Charge<'a>>.own(t, result) &*& result.budget == self.budget &*& result.bytes == self.bytes;
    //@ on_unwind_ens false;
    {
        let bytes = self.bytes;
        //@ let k = 'a;
        //@ open <Reservation<'a>>.own(t, self);
        //@ open Reservation_valid('a, t, ?b, bytes);
        //@ assert [_]MemoryBudget_cells_borrow('a, t, b, ?limit, ?gr, ?gc, ?w);
        //@ open MemoryBudget_cells_borrow('a, t, b, limit, gr, gc, w);
        //@ open MemoryBudget_shared('a, t, b, limit, gr, gc, w);
        //@ open thread_token(t);
        //@ thread_token_split(t, MaskTop, MaskNshrSingle(ref_origin(b)));
        //@ open_nonatomic_borrow('a, t, MaskNshrSingle(ref_origin(b)), q);
        //@ open MemoryBudget_cells(ref_origin(b), limit, gr, gc, w)();
        //@ assert (*ref_origin(b)).occupied |-> ?oc &*& (*ref_origin(b)).available |-> ?av;
        //@ let o = std::cell::Cell_value(oc.0);
        //@ let a = std::cell::Cell_value(av.0);
        //@ open MemoryBudget_ledger(limit, o, a, gr, gc, w);
        //@ points_to_limits(&(*ref_origin(b)).occupied);
        //@ points_to_limits(&(*ref_origin(b)).available);
        //@ token_merge(gr, w, limit - o - a, bytes);
        //@ token_split(gc, w, o, bytes);
        //@ charge_of_token(gc, w, bytes);
        //@ let poccupied0 = precreate_ref(&(*b).occupied);
        //@ ledger_cell::init_ref_LedgerCell(poccupied0);
        //@ leak ref_initialized(poccupied0);
        //@ let poccupied1 = precreate_ref(&(*b).occupied);
        //@ ledger_cell::init_ref_LedgerCell(poccupied1);
        //@ leak ref_initialized(poccupied1);
        #[cfg(verus_keep_ghost)]
        proof! {
            g.borrow().pending_bound(token.borrow(), bytes);
        }
        unsafe {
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
            )
        };
        //@ close_points_to(&(*ref_origin(b)).occupied);
        //@ close MemoryBudget_ledger(limit, o + bytes, a, gr, gc, w);
        //@ close MemoryBudget_cells(ref_origin(b), limit, gr, gc, w)();
        //@ close_nonatomic_borrow();
        //@ thread_token_merge(t, mask_diff(MaskTop, MaskNshrSingle(ref_origin(b))), MaskNshrSingle(ref_origin(b)));
        //@ close thread_token(t);
        //@ open_frac_borrow('a, ref_initialized_(b), q);
        //@ open [?fi]ref_initialized_::<MemoryBudget>(b)();
        #[cfg(verus_keep_ghost)]
        proof! {
            g.borrow_mut().remove_pending(token.get(), bytes);
            let tracked t = g.borrow_mut().add_charge(bytes);
            *charge_token.borrow_mut() = Some(t);
        }
        let charge = Charge {
            budget: self.budget,
            bytes,
        };
        //@ close [fi]ref_initialized_::<MemoryBudget>(b)();
        //@ close_frac_borrow(fi, ref_initialized_(b));
        //@ close MemoryBudget_shared('a, t, b, limit, gr, gc, w);
        //@ leak MemoryBudget_shared('a, t, b, limit, gr, gc, w);
        //@ close MemoryBudget_cells_borrow('a, t, b, limit, gr, gc, w);
        //@ leak MemoryBudget_cells_borrow('a, t, b, limit, gr, gc, w);
        //@ close Charge_valid('a, t, b, bytes);
        //@ close <Charge<'a>>.own(t, charge);
        // The reservation becomes occupied without restoring available bytes.
        core::mem::forget(self);
        charge
    }
}
impl<'a> Drop for Reservation<'a> {
    #[inline]
    fn drop(&mut self)
    //@ req thread_token(?t) &*& [?q]lifetime_token('a) &*& <Reservation<'a>>.full_borrow_content(t, self)();
    //@ ens thread_token(t) &*& [q]lifetime_token('a) &*& (*self).budget |-> ?budget &*& [_]MemoryBudget_share('a, t, budget) &*& (*self).bytes |-> ?bytes &*& struct_Reservation_padding(self);
    //@ on_unwind_ens false;
    {
        //@ let k = 'a;
        //@ open <Reservation<'a>>.full_borrow_content(t, self)();
        //@ open <Reservation<'a>>.own(t, ?r);
        //@ open Reservation_valid('a, t, r.budget, r.bytes);
        //@ assert [_]MemoryBudget_cells_borrow('a, t, r.budget, ?limit, ?gr, ?gc, ?w);
        //@ open MemoryBudget_cells_borrow('a, t, r.budget, limit, gr, gc, w);
        //@ open MemoryBudget_shared('a, t, r.budget, limit, gr, gc, w);
        //@ open thread_token(t);
        //@ thread_token_split(t, MaskTop, MaskNshrSingle(ref_origin(r.budget)));
        //@ open_nonatomic_borrow('a, t, MaskNshrSingle(ref_origin(r.budget)), q);
        //@ open MemoryBudget_cells(ref_origin(r.budget), limit, gr, gc, w)();
        //@ assert (*ref_origin(r.budget)).occupied |-> ?oc &*& (*ref_origin(r.budget)).available |-> ?av;
        //@ let o = std::cell::Cell_value(oc.0);
        //@ let a = std::cell::Cell_value(av.0);
        //@ open MemoryBudget_ledger(limit, o, a, gr, gc, w);
        //@ points_to_limits(&(*ref_origin(r.budget)).available);
        //@ token_merge(gr, w, limit - o - a, r.bytes);
        //@ let pa0 = precreate_ref(&(*r.budget).available);
        //@ ledger_cell::init_ref_LedgerCell(pa0);
        //@ leak ref_initialized(pa0);
        //@ let pa1 = precreate_ref(&(*r.budget).available);
        //@ ledger_cell::init_ref_LedgerCell(pa1);
        //@ leak ref_initialized(pa1);
        unsafe {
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
            )
        };
        //@ close_points_to(&(*ref_origin(r.budget)).available);
        //@ close MemoryBudget_ledger(limit, o, a + r.bytes, gr, gc, w);
        //@ close MemoryBudget_cells(ref_origin(r.budget), limit, gr, gc, w)();
        //@ close_nonatomic_borrow();
        //@ thread_token_merge(t, mask_diff(MaskTop, MaskNshrSingle(ref_origin(r.budget))), MaskNshrSingle(ref_origin(r.budget)));
        //@ close thread_token(t);
        //@ close MemoryBudget_shared('a, t, r.budget, limit, gr, gc, w);
        //@ leak MemoryBudget_shared('a, t, r.budget, limit, gr, gc, w);
        //@ close MemoryBudget_share('a, t, r.budget);
        //@ leak MemoryBudget_share('a, t, r.budget);
    }
}
#[must_use]
#[cfg_attr(verus_keep_ghost, verus_verify)]
pub struct Charge<'a> {
    budget: &'a MemoryBudget,
    bytes: usize,
}
impl<'a> Charge<'a> {
    #[cfg(feature = "alloc")]
    #[cfg_attr(verus_keep_ghost, verus_verify)]
    pub(crate) fn retain(self)
    //@ req thread_token(?t) &*& [?q]lifetime_token('a) &*& <Charge<'a>>.own(t, self);
    //@ ens thread_token(t) &*& [q]lifetime_token('a) &*& Charge_valid('a, t, self.budget, self.bytes);
    //@ on_unwind_ens false;
    //@ safety_proof { assert [_]lifetime_token('a); let outcome = call(); match outcome { returning(r) => { leak Charge_valid('a, _t, self.budget, self.bytes); } unwinding => {} } }
    {
        //@ open <Charge<'a>>.own(t, self);
        core::mem::forget(self);
    }
}
impl<'a> Drop for Charge<'a> {
    #[inline]
    fn drop(&mut self)
    //@ req thread_token(?t) &*& [?q]lifetime_token('a) &*& <Charge<'a>>.full_borrow_content(t, self)();
    //@ ens thread_token(t) &*& [q]lifetime_token('a) &*& (*self).budget |-> ?budget &*& [_]MemoryBudget_share('a, t, budget) &*& (*self).bytes |-> ?bytes &*& struct_Charge_padding(self);
    //@ on_unwind_ens false;
    {
        //@ open <Charge<'a>>.full_borrow_content(t, self)();
        //@ open <Charge<'a>>.own(t, ?c);
        //@ open Charge_valid('a, t, c.budget, c.bytes);
        //@ assert [_]MemoryBudget_cells_borrow('a, t, c.budget, ?limit, ?gr, ?gc, ?w);
        //@ open MemoryBudget_cells_borrow('a, t, c.budget, limit, gr, gc, w);
        //@ close MemoryBudget_share('a, t, c.budget);
        //@ leak MemoryBudget_share('a, t, c.budget);
        //@ close MemoryBudget_cells_borrow('a, t, c.budget, limit, gr, gc, w);
        //@ leak MemoryBudget_cells_borrow('a, t, c.budget, limit, gr, gc, w);
        //@ close Charge_valid('a, t, c.budget, c.bytes);
        //@ open_frac_borrow('a, ref_initialized_(c.budget), q/2);
        //@ open [?fi]ref_initialized_::<MemoryBudget>(c.budget)();
        unsafe {
            self.budget.release(
                self.bytes,
                #[cfg(verus_keep_ghost)]
                &mut Tracked::assume_new(),
                #[cfg(verus_keep_ghost)]
                Tracked::assume_new(),
            )
        };
        //@ close [fi]ref_initialized_::<MemoryBudget>(c.budget)();
        //@ close_frac_borrow(fi, ref_initialized_(c.budget));
    }
}
// Verification build only: the ledger predicate, the token relations and the
// models of the two `Drop` bodies (docs/premise-proofs.md, unit 2, "Ledger
// proof with real ghost parameters"; the `Drop` bodies and their models are
// pinned by scripts/pinned_drop.py).
// Models of the two `Drop` bodies: with every `#[cfg(verus_keep_ghost)]`
// argument and `proof!` statement removed, each model body is its `Drop` body
// token for token (checked by scripts/pinned_drop.py). Only the ghost
// arguments differ: the model passes the caller's ghost ledger and token,
// the unverified `Drop` passes `Tracked::assume_new()`.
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
    impl<P: super::AllocationPolicy> Sealed for &P {}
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
pub enum Accounting<'a> {
    Unmetered,
    Local(&'a MemoryBudget),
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
        }
    }
    #[inline]
    pub(crate) fn release(self, bytes: usize) {
        match self {
            Self::Unmetered => {}
            Self::Local(b) => unsafe {
                b.release(
                    bytes,
                    #[cfg(verus_keep_ghost)]
                    &mut Tracked::assume_new(),
                    #[cfg(verus_keep_ghost)]
                    Tracked::assume_new(),
                )
            },
        }
    }
}
#[cfg(feature = "alloc")]
pub(crate) enum AccountingReservation<'a> {
    Local(Reservation<'a>),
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
        }
    }
}
#[cfg(feature = "alloc")]
pub(crate) enum AccountingCharge<'a> {
    Local(Charge<'a>),
}
#[cfg(feature = "alloc")]
impl AccountingCharge<'_> {
    #[inline]
    pub(crate) fn retain(self) {
        match self {
            Self::Local(c) => c.retain(),
        }
    }
}

#[cfg(all(test, feature = "alloc"))]
#[path = "../tests/support/policy_ownership.rs"]
mod policy_ownership_tests;
