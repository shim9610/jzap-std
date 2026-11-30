# VeriFast: auxiliary proofs of `Capacity<T>`, `layout::array` and the local budget ledger

Status: auxiliary tool, adopted by owner decision. The primary method for the
premises of the source certificate stays the Kani-based closure described in
[`docs/premise-proofs.md`](../premise-proofs.md). The VeriFast results below are
supplementary evidence. They change no disposition in
`scripts/premise_status.py` or in the certificate.

Two subset crates are checked: `capacity` (this section up to
[Scaling limits](#scaling-limits-found-in-the-evaluation-spikes)) and
`budget`, the issue #16 unit 2 probe of the local budget ledger
([Budget ledger probe](#budget-ledger-probe-issue-16-unit-2)). Since the
owner approval of 2026-11-30 the budget proof is narrowed: the ledger
conservation is proved by the Verus direct target `local-budget`, and VeriFast
checks the numeric kernels and the real-build `LedgerCell` for every word
([Scope narrowed](#scope-narrowed-2026-11-30-passing)). Its earlier
conservation proof, and why its port to the ledger cell wrapper did not pass,
are kept below as history.

VeriFast is a verification tool dependency only. It is downloaded to a cache
outside the repository; the product crate, its manifest, lock file and build
are unchanged, so the product machine code is unaffected.

## What is proved (Capacity)

The proof runs on a subset crate assembled from the current `src/` (see
[Workflow](#workflow)). The subset contains `src/arithmetic.rs`,
`src/arithmetic/checked.rs` (without its two trailing `TryClone` impls),
`src/arithmetic/bounded.rs`, `src/capacity.rs`, `src/error.rs`,
`src/layout.rs` and `src/layout/numeric.rs`, under a new root that declares
only those modules.

VeriFast proves each specification below for every element type `T` (the
proof is generic in `T`; no instantiation is chosen), with `usize` and
`isize` of the LP64 target `x86_64-unknown-linux-gnu`. Every specified
function also has `on_unwind_ens false`: it does not unwind.

The invariant of `Capacity<T>` is its ownership predicate:

```text
<Capacity<T>>.own(t, c) = is_valid_layout(c.count * size_of::<T>(), align_of::<T>())
is_valid_layout(size, align) = align is a power of two && size <= isize::MAX - isize::MAX % align
```

For a safe function VeriFast also checks a `safety_proof`: the specification
implies the generated semantic type of the function, so every `Capacity<T>`
returned by a safe constructor satisfies the invariant, and every safe
caller may rely on it.

| Function | Class | Proved specification |
| --- | --- | --- |
| `layout::numeric::array_ceiling` | verified | `result == if size == 0 { usize::MAX } else { isize::MAX / size }` |
| `layout::numeric::array_bytes` | verified | `Ok(bytes)` implies `bytes == count * size` and `bytes <= isize::MAX`; `Err(e)` implies `e == Error::Layout` |
| `layout::array<T>` | verified on a rewrite, refined | `Ok(l)` implies `is_valid_layout(count * size_of::<T>(), align_of::<T>())`, `l.size() == count * size_of::<T>()`, `l.align() == align_of::<T>()`; `Err(e)` is an owned `Error` |
| `capacity::logical_capacity` | verified | `result == if size == 0 { limit } else { stored }` |
| `Capacity::<T>::empty` | verified | `result.count == if size_of::<T>() == 0 { limit } else { 0 }`; the result satisfies the invariant |
| `Capacity::<T>::try_new` | verified | `Ok((c, l))` implies `c.count == count`, the byte bound, and the two fields of `l`; the result satisfies the invariant |
| `Capacity::<T>::from_validated_raw` (unsafe) | verified | Under `req is_valid_layout(count * size_of::<T>(), align_of::<T>())`: `result.count == count` and the result satisfies the invariant |
| `Capacity::<T>::layout` | verified | Under the invariant: `count * size_of::<T>() <= isize::MAX` (the `wrapping_mul` does not wrap), `result.size() == count * size_of::<T>()`, `result.align() == align_of::<T>()`, so the `from_size_align_unchecked` precondition holds |
| `Checked::<T>::new`, `Checked::<T>::get` | verified | `result == Checked(value)`, `result == self.0` |
| `arithmetic::bounded::wrapping_mul` | verified | `left * right <= usize::MAX` implies `result == left * right` |
| `Capacity::<T>::for_slice` | skipped (specless) | Not checked. A constructor of `Capacity<T>`: VeriFast does not show that it establishes the invariant. Only the Kani harness `closure_slice_capacity_matches_the_slice_layout` covers it, for named instantiations |
| `Capacity::<T>::get`, `clone`, `sub`, `adopted_capacity` | skipped (specless) | Not checked |
| `wrapping_add`, `wrapping_sub`, the `Checked` operators, the `TryArithmetic`/`WrappingArithmetic` impls, `Display`/`From` impls | skipped (specless) | Not checked |
| Items under `cfg(verus_keep_ghost)` or `cfg(kani)` | not compiled | Not part of the VeriFast run |
| Derived impls (`Clone`, `Copy`, `Debug`, `PartialEq`, `Eq`, `PartialOrd`, `Ord`, `Hash`) | not specified | Not checked |

VeriFast reports `0 errors found (170 statements verified)`.

The full per-function table, with every `fn` of the subset and its class, is
the `functions` list of
[`tools/verifast/proofs/capacity/manifest.json`](../../tools/verifast/proofs/capacity/manifest.json);
`check.py` fails if the subset gains or loses a `fn` that the list does not
classify, if a `verified` function is missing from VeriFast's log, or if
VeriFast verifies a function the list does not name.

### Kani half for `layout::array`

The rewrite of `layout::array` exists only because VeriFast 26.10 cannot
verify the closure passed to `Result::map_err`. The refinement checker
connects the original to the rewrite. In addition, Kani checks the VeriFast
postcondition on the original product function (with `map_err`), for every
`count`, at `u8`, `u64`, `[u8; 1600]` and a 64-byte-aligned type
([`tools/verifast/kani/array_spec.rs`](../../tools/verifast/kani/array_spec.rs)).
The harnesses run on an assembled copy of the product crate under
`target/verification/verifast/kani-crate/`, where the file is appended to the
`cfg(kani)` module `src/layout/proofs.rs`; `src/` itself is not changed.
The unsupported-construct checks Kani reports (`caller_location`, the
`rust_begin_unwind` foreign call) have status SUCCESS: they are not reached.

## Workflow

```text
src/ (current) ─┐
                ├─ assemble ─> original crate ─┐
manifest.json ──┤                               ├─ refinement checker: original refines verified
stored files ───┴─ assemble ─> verified crate ─┴─ VeriFast: verified satisfies its specs
```

1. `tools/verifast/setup.py` downloads the pinned release
   ([pin](#version-pin)) to `~/.cache/jzap/verifast/26.10` (or
   `$XDG_CACHE_HOME`), checks the recorded sha256, unpacks it into a fresh
   `install/` directory, applies
   [`std-spec-overlay.patch`](../../tools/verifast/std-spec-overlay.patch)
   with exact context against pinned base files, and checks that
   `rustup` has `nightly-2026-09-25` with `rustc-dev` and `llvm-tools`
   (`--install-toolchain` installs it; nothing is installed without it).
2. `tools/verifast/check.py` assembles the subset crates of each proof
   under `target/verification/verifast/<proof>/` from its manifest (for
   the budget proof also a desugared side, see
   [Structural changes](#structural-changes-each-checked)):
   - original side: each module is the product file (`product`) or a pinned
     prefix of it (`product-cut`, `src/arithmetic/checked.rs` lines 1-137;
     the dropped part has its own sha256);
   - verified side: the product file (`product`), a stored annotated copy
     (`annotations-only`), or a stored rewrite (`rewrite`, only
     `src/layout.rs`).
   No copy of a product file whose content must equal `src/` is stored in
   the repository.
3. Identity: each product file must equal the sha256 pinned in the
   manifest. A changed `src/` file fails the check; that is the signal to
   re-review the proof and update the pin. Original-side files are compared
   byte for byte with the product bytes (or the cut).
4. Comment strip: each `annotations-only` file must equal its original side
   after removing VeriFast comments (`/*@ ... @*/`, `//@ ...`). The
   comparison lexes both files with rustc's comment and literal rules
   (nested block comments, string, raw string, byte and char literals), so a
   `/*@` inside a string literal is not removed, and compares the remaining
   tokens ignoring whitespace. Ordinary comments must match too.
5. Inventory and trusted lemmas: every `fn` of the original side is
   classified in the manifest, and every `assume(..)` in the verified side
   is inside a lemma on the trusted list.
6. VeriFast on the verified crate:
   `verifast -skip_specless_fns -allow_assume -allow_dead_code -verbose 1 -rustc_args '--edition=2024 --cfg feature="alloc"' src/lib.rs`.
   The first three flags are those of the evaluation spikes; `-verbose 1`
   only adds the per-function log. What the flags hide:
   - `-skip_specless_fns`: functions without `req`/`ens` are not verified
     at all, not even against their generated safety specification. They
     are the `skipped-specless` rows above.
   - `-allow_assume`: `assume(..)` is accepted in ghost code. There are
     exactly two, both `assume(false)` in variance lemmas (below).
   - `-allow_dead_code`: code that symbolic execution finds unreachable is
     not reported as an error.
7. Refinement checker: `refinement-checker --rustc-args '--edition=2024 --cfg feature="alloc"' original/src/lib.rs verified/src/lib.rs`
   must report `No refinement errors found`. It also compares the text of
   each file pair outside VeriFast comments: in the spikes it rejected an
   attribute change (`#[inline(never)]`) and an added `#[repr(C)]` that way.
8. Kani half (above), then the negative controls.

### Negative controls

Each control mutates a fresh copy and must be rejected by the named check.

| Control | Mutation | Must be rejected by |
| --- | --- | --- |
| `refinement-array-returns-capacity` | the `Err` arm of the `array` rewrite returns `Error::Capacity` | refinement checker (VeriFast accepts it: its spec allows any owned `Error`) |
| `verifast-array-spec-count-below-5` | `array` postcondition strengthened with `count < 5` | VeriFast |
| `verifast-capacity-invariant-dropped` | `<Capacity<T>>.own` defined as `true` | VeriFast (in `Capacity::layout`: `Cannot prove 0 < alignof(T)`, a fact only the invariant supplied) |
| `strip-non-comment-edit` | `#[inline]` to `#[inline(never)]` in `capacity.rs` | comment-strip check and refinement checker |
| `identity-product-changed` | one character added to a temporary copy of `src/capacity.rs` | identity check |
| `kani-wrong-size-postcondition` | Kani harness asserting `l.size() == count` for `u64` | Kani |

The controls are stored as data in
[`tools/verifast/proofs/capacity/controls.json`](../../tools/verifast/proofs/capacity/controls.json).
Unit tests of the manifest, identity, cut and comment-strip logic are in
`scripts/test_verify.py` (`VeriFastTests`); they do not run VeriFast.

## Trusted base

Everything below is trusted, not checked by this workflow.

- The nightly compiler `nightly-2026-09-25` (`rustc 1.100.0-nightly
  (f7575a9da 2026-09-24)`) and VeriFast's MIR exporter
  (`vf-rust-mir-exporter`, linked against that compiler's `rustc_driver`).
  The product is built with stable 1.95; VeriFast sees the MIR of the
  nightly compiler.
- VeriFast 26.10 itself (symbolic execution, its SMT back end) and the std
  specifications it ships (`bin/rust/**/*.rsspec`), including
  `Layout::from_size_align_unchecked`, `ok_or`, `Option`/`Result` and the
  `is_valid_layout` lemmas.
- Our overlay additions in `tools/verifast/std-spec-overlay.patch`, each
  marked `JZAP-OVERLAY (trusted)` with the reason it is needed. The patch is
  shared by both proofs; the items added for the budget proof are listed in
  [Budget ledger probe: trusted base](#trusted-base-added-by-the-budget-probe)
  and are not used by the Capacity proof. For Capacity:
  - spec of `usize::checked_mul`, `usize::checked_div`,
    `usize::wrapping_mul` (called by `array_bytes`, `array_ceiling`,
    `bounded::wrapping_mul`);
  - spec of `Layout::from_size_align` (called by `array`; `Ok` implies
    `is_valid_layout` and the fields, `Err` unconstrained);
  - `from_residual`: `on_unwind_ens true` replaced by
    `typeid(E) != typeid(F)`, i.e. the identity `From` used by `?` on
    `Result<_, Error>` does not unwind;
  - axiom `close_tuple_2_own`, mirroring the shipped `close_tuple_4_own`
    (the safety proof of `try_new` returns a pair).
- The refinement checker's OCaml models of std functions and of MIR
  semantics.
- Two `assume(false)` lemmas: `Capacity_own_mono` and `Checked_own_mono`,
  the variance obligations of the two ownership predicates. VeriFast's own
  `RawVec` proof discharges this obligation the same way (VeriFast issue
  #610). `check.py` fails if any other `assume` appears.
- The byte-identity glue: `check.py`'s assembly, sha256 pins and comment
  strip connect the subset crate to `src/`. The subset root
  (`tools/verifast/proofs/capacity/lib.rs`) is not a product file; the
  product's `lib.rs` is not checked.

## What is not checked

- Unwind paths in the refinement checker: it does not compare unwinding
  behaviour of original and verified. (VeriFast's `on_unwind_ens false`
  applies to the verified side.)
- Storage liveness (`StorageLive`/`StorageDead`) in the refinement checker.
- `&mut` and `Box` aliasing: VeriFast does not check the Tree Borrows (or
  Stacked Borrows) model; Miri covers executed paths elsewhere.
- Specless and derived functions (table above), in particular
  `Capacity::for_slice`.
- The callers of `Capacity::from_validated_raw` (`src/deque.rs:512`,
  `src/vec/ownership.rs:32`) are outside the subset; VeriFast proves the
  function under its `req` and does not show that those callers establish
  it.
- Other targets: only `x86_64-unknown-linux-gnu` (LP64) was run. 32-bit and
  other platforms are not checked by this workflow.
- The product crate as a whole: the result is on the subset crate.

## Version pin

All in [`tools/verifast/pin.json`](../../tools/verifast/pin.json):

| Item | Value |
| --- | --- |
| Tag | `26.10` (released 2026-10-05) |
| Source commit of the tag | `f76012fb518703b1d98e243ac4f487f16877cfcb` |
| Archive | `verifast-26.10-linux.tar.gz` from `github.com/verifast/verifast/releases/download/26.10/` |
| sha256 | `5ad2a65997457fd5996a27f93107ef7e52c90c0d12b63b6e67f7acbc73e90efd` (recorded from the downloaded archive; the release publishes no checksum) |
| Toolchain | `nightly-2026-09-25` with `rustc-dev`, `llvm-tools` |
| Overlay base files | sha256 of `bin/rust/prelude.rsspec` and `bin/rust/std/lib.rsspec` |

## Reproduce

```sh
python3 tools/verifast/setup.py                    # download (cached), verify, unpack, overlay
python3 tools/verifast/check.py                    # setup + all checks + controls of both proofs
python3 tools/verifast/check.py --proof budget     # one proof (repeatable)
bash scripts/verify.sh --check verifast            # the same through the runner (--area all/foundation: both,
                                                   # vec: capacity, budget: budget)
python3 scripts/test_verify.py                     # includes VeriFastTests
```

`check.py` writes `target/verification/verifast/summary.json` (tool
versions, flags and what they hide, statement counts, per-function coverage,
trusted list, control results; checks are named `<proof>:<check>`) and the
logs under `target/verification/verifast/<proof>/logs/`. Exit status 1 on any
failure.

`--check verifast` is local only. It is in neither the quick nor the full
profile of `scripts/verify.py` (the full profile is not run by any
workflow either; the check is kept out because it downloads a tool and
needs a nightly toolchain) and in no CI workflow.

Last run of the Capacity proof alone (2026-11-28, product tree `09e9247`
plus that tooling, fresh download and unpack): all checks passed; VeriFast
170 statements, 0.6 s; refinement checker 0.8 s; Kani 4 of 4 harnesses,
7.4 s (the negative harness failed as required); 6 of 6 controls rejected.

Last run of both proofs (2026-11-29, product tree `82811c0` plus the budget
probe tooling, cached archive, fresh unpack with the extended overlay):
`python3 tools/verifast/check.py`, all 20 checks passed in 54.7 s wall. Capacity: VeriFast
170 statements, 0.7 s; refinement 1.1 s; Kani 4 of 4, 29.5 s (cold
target); 6 of 6 controls rejected. Budget: see
[Budget ledger probe: run](#run).

## Budget ledger probe (issue #16 unit 2)

Status: narrowed on 2026-11-30 ([Scope narrowed](#scope-narrowed-2026-11-30-passing));
the subsections up to the port are the history of the conservation proof that
it replaced. Auxiliary, no disposition change. Unit 2 of
[`docs/premise-proofs.md`](../premise-proofs.md#unit-2-budget-ledger)
stopped because "charge ownership" (every release, commit or cancel moves
bytes that a live reservation or charge holds) is a conservation invariant
over the live tokens of many owners, which the Kani owner closure cannot
state. This probe asks whether VeriFast's separation logic can state and
prove it. Plan and outcome:

| Step | Outcome |
| --- | --- |
| 1. Local ledger: predicates, token transitions, invariant and conservation | Verified, for every word (LP64), on a subset crate; trusted items below |
| 2. One bare-count release site | Stopped. Every product site reaches the ledger through `Accounting::release(self: Accounting<'a>, ..)`, and VeriFast 26.10 rejects a specification of any function with a parameter of an enum type with a lifetime argument (`Lifetime arguments are not yet supported here`, reproduced on a 3-line crate). `storage::deallocate` takes an `Accounting<'_>` as well. The retained-charge protocol is shown instead by a non-product harness at the `MemoryBudget` level |
| 3. Concurrent ledger | Not attempted (stopped at step 2). Observations below |
| 4. Controls | 8 of 8 rejected |

### The ledger as VeriFast sees it

The proof is a semantic-typing (RustBelt-style) proof: every safe function
of the ledger is checked against VeriFast's generated specification of its
type, either directly or through a `safety_proof` that derives it from a
functional specification.

- `<MemoryBudget>.own(t, b)`: `0 <= occupied`, `0 <= available`,
  `occupied + available <= limit` (the `Cell` values).
- `<MemoryBudget>.share(k, t, l)`: a fractured borrow of `limit` and the
  padding at `l`, and a non-atomic borrow (thread `t`) of the two cells at
  the place `l` was derived from, holding the ledger
  `MemoryBudget_ledger(limit, occupied, available, gr, gc, w)`:
  - `occupied + available <= limit <= usize::MAX`;
  - `[1 - byte_frac(w, limit - occupied - available)]` of ghost cell `gr`;
  - `[1 - byte_frac(w, occupied)]` of ghost cell `gc`.
- `<Reservation<'a>>.own(t, r)`: `r.bytes` is a usize, the budget
  reference is initialized for `'a`, the ledger's share for `'a`, and a
  reservation token: `[byte_frac(w, r.bytes)]` of `gr` (nothing for 0 bytes).
- `<Charge<'a>>.own(t, c)`: the same with a charge token on `gc`. The
  predicate `Charge_valid('a, t, budget, bytes)` is this own predicate
  without the value, so it can be carried by an owner after `retain`.

`byte_frac(w, n)` is the real `n / 2^64`. VeriFast's Rust ghost language has
no integer-to-real conversion, so it is defined by the binary expansion of
`n` (`bits_real`, a fixpoint over a 64-step `nat`), and its additivity,
positivity and bounds are lemmas proved in the file
(`bits_real_add`, `bits_real_pos`, `bits_real_below`, `byte_frac_*`).
The word width `w` is kept symbolic (`new_word`), because VeriFast would
otherwise unfold the fixpoint 64 levels deep in every proof.

Conservation is the reading of the ledger: `gr` and `gc` are created whole
when the ledger is shared, every token fraction is split from the ledger
(`token_split`) or merged back into it (`token_merge`), and the fractions of
one ghost cell held anywhere sum to at most 1. So the tokens outside the
ledger hold exactly `reserved = limit - occupied - available` and
`occupied` bytes, counting tokens that were leaked by `mem::forget` and the
charges an owner retained; the bytes already reserved or charged when the
ledger was shared are one leaked token each. Merging a token proves
`bytes <= reserved` (commit, cancel) or `bytes <= occupied` (release);
`charges_within_occupied` proves explicitly that any two charge tokens of
one ledger hold at most `occupied` bytes together.

| Function | Class | What VeriFast checked |
| --- | --- | --- |
| `MemoryBudget::new` | verified, safety proof | establishes `own` |
| `limit`, `occupied`, `available`, `reserved` | verified, safety proof | the values read; `reserved == limit - available - occupied` under the invariant |
| `MemoryBudget::reserve` | verified (lifetime named, edit), safety proof | `Ok(r)`: `bytes <= available`, `available` decreases by `bytes`, the reserved total grows by `bytes`, `r` owns a reservation token of `bytes`; `Err`: nothing changes. Uses the aliasing axiom `shared_ref_param_initialized` (below) |
| `MemoryBudget::release` | verified, `unsafe` on the verified side (edit) | precondition `Charge_valid(k, t, self, bytes)`: consumes exactly one charge of `bytes`; `occupied` decreases and `available` increases by `bytes`; the reserved total is unchanged |
| `Reservation::commit` | verified (generated spec plus `result.budget`, `result.bytes`) | the reservation's bytes move from the reserved to the charged total; returns a charge token of the same bytes |
| `Drop for Reservation` (cancel) | verified (impl header desugared) | the reservation's bytes move from the reserved total to `available` |
| `Charge::retain` | verified (impl header desugared), safety proof | returns `Charge_valid` to the caller instead of leaking it |
| `Drop for Charge` | verified (impl header desugared; `unsafe` block, edit) | releases exactly its own charge |
| `budget_numeric::{pending, reserve, credit, retire}`, `bounded::{wrapping_add, wrapping_sub, wrapping_mul}` | verified | exact results in the non-wrapping case; `reserve`'s error is owned |
| harness `retained_charge_round_trip` (subset root, not product) | verified | `commit`, then `retain`, then the bare-count `release(bytes)` consumes the retained charge. Stated for `'static`: VeriFast 26.10 instantiates the erased lifetime arguments of calls in a verified body as `'static` |
| `Accounting::{release, reserve, same_domain, is_metered}`, `AccountingReservation::commit`, `AccountingCharge::retain` | skipped (specless) | not checked: `Accounting<'a>`, `AccountingReservation<'a>` and `AccountingCharge<'a>` are enums with a lifetime argument (see step 2) |
| `Budget`/`Unmetered`/`&P` `AllocationPolicy` and `TryClone` impls | skipped (specless) | not checked |
| derived `Debug`, `Clone`, `Copy` | not specified | not checked |

Each verified safe function also satisfies its type (no undefined
behaviour from safe callers) and does not unwind (`on_unwind_ens false`).
VeriFast reports `0 errors found (633 statements verified)`; the
budget proof runs without `-allow_assume` and has no `assume`.

### Structural changes, each checked

| Change | Why | Check |
| --- | --- | --- |
| `src/budget.rs`: 15 dropped line ranges (the `owned` module and its re-exports and `Sealed` impls; the `concurrent` and `admission` modules, their re-exports and every `Concurrent` variant and arm) | `OwnedBudget` holds `Rc`/`Arc`; VeriFast cannot build the default share predicate of `ConcurrentBudget<'a>(pub &'a ConcurrentMemoryBudget)` | each range starts with a `#[cfg(..)]` attribute and is pinned by its own sha256 (manifest `product-drop-lines`); the kept items are those the product compiles for a target without pointer atomics, without the `owned` module |
| three impl headers: `impl Drop for Reservation<'_>`, `impl Charge<'_>`, `impl Drop for Charge<'_>` get a named lifetime (`desugar`) | VeriFast rejects a `Drop` impl whose type arguments are not its parameters; the refinement checker rejects any change of an impl header | the MIR (`rustc +nightly-2026-09-25 -Zunpretty=mir`, impl source spans removed) of the original and the desugared crate is identical, 217 functions |
| four code edits on the verified side (`edits`): `reserve<'a>(&'a self ..) -> Result<Reservation<'a>, Error>`; `unsafe fn release`; `unsafe { .. }` around its two calls | the bare-count `release` is correct only when the caller holds a charge of exactly those bytes, which its safe type cannot express; as an `unsafe fn` it carries that precondition and every verified caller must establish it | the verified side without VeriFast comments equals the desugared side with exactly these edits, token for token; the refinement checker shows that the desugared side refines the verified side |
| subset root (`tools/verifast/proofs/budget/lib.rs`, not a product file): a stand-in `TryClone` (`try_clone` only, and `&T`); `impl !Sync for MemoryBudget`, `impl !Send for Reservation<'_>`, `impl !Send for Charge<'_>`; the harness | VeriFast 26.10 treats the opaque std `Cell<T>` as Sync when `T` is, so it would demand a thread-independent share predicate; rustc already derives the three facts | the auto-trait probe compiles the original side with the stable product toolchain (`rustc +1.95.0`), without the impls, with assertions that fail to compile if any fact is false |

Known limits of the refinement checker apply to the desugared-to-verified
step: it does not compare unwind paths or storage liveness, and it compares
the text outside function bodies. The MIR comparison is a textual
comparison of rustc's MIR dump; it is not a proof of semantic equivalence,
but the three changes only name an elided lifetime.

### Trusted base added by the budget probe

Added to `std-spec-overlay.patch`, each marked `JZAP-OVERLAY`; none is
proved. All other items of the [Trusted base](#trusted-base) apply too.

| Item | Statement | Why needed |
| --- | --- | --- |
| `Cell_value`, `Cell::new`, `Cell::get`, `Cell::set` | `Cell_value(c)` is the value a `Cell` holds; `new(v)` holds `v`; `get`/`set` read/write the place the reference was derived from (`*ref_origin(self) |-> c`) | VeriFast 26.10 declares `Cell<T>` as an opaque struct with no methods |
| `close_Cell_own` | `<Cell<T>>.own(t, c)` follows from `<T>.own(t, Cell_value(c))` | the `MemoryBudget_drop` obligation |
| `init_ref_Cell` | a shared reference to a `Cell<T>` needs no initialization, as VeriFast already assumes for `UnsafeCell` | creating `&self.occupied` and `&self.available`, and `init_ref_MemoryBudget` |
| `usize::wrapping_add` | the non-wrapping result | `bounded::wrapping_add` |
| `mem::forget` | the shipped requirement `<T>.own(t, value)` is removed (`forget` runs no code on its argument) | `commit` and `retain` forget a token whose accounting the proof has already moved; with the shipped spec the moved token would have to be handed to `forget` |
| axiom `upcast_usize` | `upcast::<usize, usize>(x) == x` | the variance obligations `Reservation_own_mono` and `Charge_own_mono` cast the `usize` field with `upcast`. This replaces an `assume(false)` variance lemma; the two of the Capacity proof are unchanged |
| axiom `shared_ref_param_initialized` (aliasing model) | `[_]T.share(k, t, l)` implies `[_]frac_borrow(k, ref_initialized_(l))` | VeriFast 26.10's generated specification of a `&'a T` parameter omits that the reference is initialized, so a safe method cannot pass `self` on to another `&self` method (the implicit reborrow requires it). Used once, in the safety proof of `reserve`, which calls `self.available()`. As stated it would also apply to a share of a place, which is not a reference; this is a trust gap in the aliasing model, which VeriFast does not check completely anyway ([What is not checked](#what-is-not-checked)) |

### Controls

Stored in [`tools/verifast/proofs/budget/controls.json`](../../tools/verifast/proofs/budget/controls.json); all 8 rejected in the last run.

| Control | Mutation | Rejected by |
| --- | --- | --- |
| `verifast-release-without-charge` | the harness calls `release(bytes)` a second time after one retained charge | VeriFast: no `Charge_valid` for the second call |
| `verifast-commit-adds-one-byte` | `commit` adds `bytes + 1` to `occupied` | VeriFast (the ledger cannot be closed), refinement checker, edit list |
| `verifast-ledger-invariant-changed` | the ledger's reservation fraction stands for `limit - occupied` instead of `limit - occupied - available` | VeriFast (`MemoryBudget_share_full` cannot establish it) |
| `refinement-accounting-release-zero` | the unverified `Accounting::release` releases 0 bytes | refinement checker and edit list (VeriFast skips the function) |
| `strip-non-comment-edit` | `#[inline]` to `#[inline(never)]` in the annotations-only `budget_numeric.rs` | comment-strip check, refinement checker |
| `mir-desugar-changes-behaviour` | the desugared side credits 0 bytes in `Drop for Reservation` | MIR comparison |
| `autotrait-probe-detects-a-sync-type` | the probe also asserts that `error::Error` (Sync) is not Sync | auto-trait probe (does not compile) |
| `identity-product-changed` | one character added to a copy of `src/budget.rs` | identity check |

### What is not checked

- Step 2 for the product: none of the seven bare-count release sites
  (`storage::deallocate`, `storage::reallocate`, `CallRelease::drop`,
  `WeakRelease::drop`, `Vec::into_std`, `BTreeMap::try_append` twice) is
  verified; all reach the ledger through the unverified
  `Accounting::release`. The harness shows the owner-side protocol only at
  the `MemoryBudget` level and only for `'static`.
- The concurrent ledger (`ConcurrentMemoryBudget` and its tokens) and the
  owned budgets: cut from the subset.
- Everything listed in the Capacity [What is not checked](#what-is-not-checked),
  in particular unwind paths and storage liveness in the refinement checker,
  aliasing, other targets than LP64 `x86_64-unknown-linux-gnu`, and the
  product crate as a whole.

### Step 3, observations only

Not built. From the shipped specifications: `Atomic<usize>::fetch_add`
accepts only `SeqCst` (its `Relaxed` case is `false`), and `fetch_sub`,
`load` and `compare_exchange` require `SeqCst`; VeriFast's `Ordering` has
only `Relaxed` and `SeqCst`. The product uses `Relaxed` for every access, so
the concurrent ledger would need new trusted overlay specifications for
relaxed single-location read-modify-writes (VeriFast's logic is
sequentially consistent, so such specs would be a further trust item), an
atomic-space invariant holding the ledger's ghost fractions, and a fix for
the `ConcurrentBudget` share-predicate limitation above.

### Run

2026-11-29, product tree `82811c0` (no `src/` change),
`python3 tools/verifast/check.py --proof budget`: 11 checks passed in 17.7 s
wall (cached archive, fresh unpack): MIR comparison 0.4 s, auto-trait probe
0.1 s, VeriFast 633 statements 1.1 s, refinement checker 1.2 s, 8 of 8
controls rejected. The run of both proofs is under [Reproduce](#reproduce).

### Port to the ledger cell wrapper (2026-11-30): not passing

Owner decision 3 of 2026-11-30: update the pins so that
`python3 tools/verifast/check.py` passes again. The pins could not simply be
renewed: since `fff97e3` the two ledger words are `LedgerCell` values (a
crate-private `repr(transparent)` wrapper of `Cell<usize>` in the new file
`src/budget/ledger_cell.rs`) and since `03819df` `src/budget.rs` holds
cfg-only ghost parameters, arguments, `proof!` statements, a `verus!` block
and the two `Drop` models. The proof was ported under the existing manifest
kinds:

| Change | Kind |
| --- | --- |
| `src/budget.rs`: new sha256; 19 dropped ranges (the 15 earlier ones at their new lines, and four new ones: the cfg(verus_keep_ghost) module and imports, the `verus!` block and the two `Drop` models) | `product-drop-lines` |
| `src/budget.rs`, verified side: 11 edits (the 4 earlier ones re-anchored as 5, the lifetime edit of `reserve` now in two parts; 6 new ones that put the calls of the then unsafe `LedgerCell::get`/`set` into `unsafe` blocks in `occupied`, `reserved`, `available`, `reserve`, `commit` and the `Reservation` `Drop`; in `release`, an `unsafe fn` on the verified side, the calls need no block) | `rewrite` with `edits` |
| `src/budget/ledger_cell.rs`: new module of the subset; its cfg(verus_keep_ghost) tail (lines 41 to 85) dropped; verified side with 3 edits (`get` and `set` `unsafe`, the tail call of `get` bound to a local so that a ghost close can follow it) | `product-drop-lines`, `rewrite` with `edits` |
| Annotations: `Cell_value(x)` of a word became `Cell_value(x.0)`; `init_ref_Cell` of a word became the proved lemma `ledger_cell::init_ref_LedgerCell`; `LedgerCell` gets `own = true` and the proved lemma `LedgerCell_drop`; specifications of `LedgerCell::new`/`get`/`set` | annotations |
| Inventory (4 new functions), three controls re-anchored | manifest, `controls.json` |

No check was weakened and no trusted item was added. Result
(`check.py --proof budget`, local `target/verification/i16/unit2/dec/vf-b6`):
assemble, identity, strip, inventory, trusted-lemmas, MIR comparison,
auto-trait probe and the refinement checker pass; **VeriFast fails**, so the
budget proof does not pass and `check.py` exits 1 (the capacity proof passes).
The controls are reported as rejected, but the three VeriFast controls are
rejected only because VeriFast already fails on the unchanged crate, so they
show nothing.

The blocker is in VeriFast 26.10's handling of a struct field whose type is a
struct holding an opaque `Cell`: once the points-to chunk of a `MemoryBudget`
place is split into field chunks and rebuilt (at the return of the struct
literal in `MemoryBudget::new`, and in `MemoryBudget_share_full`), the rebuilt
`LedgerCell` value `mk_LedgerCell(c)` is no longer related to the value the
proof knew (`Cannot prove Cell_value(LedgerCell_0(MemoryBudget_occupied(result))) = 0`;
`No matching heap chunks: MemoryBudget_ledger(.., Cell_value(LedgerCell_0(mk_LedgerCell(c10))), ..)`).
A local assertion right after the same struct literal succeeds; only the
rebuilt value loses it. Minimal probes are local under
`target/verification/i16/unit2/dec/vf/` (`mini`, `mini2`, `exp` to `exp4`).
Making `MemoryBudget::new` unsafe without its value postcondition would get
past the first error, but that drops the proof that a new budget's ledger
balances, so it was not done.

### Scope narrowed (2026-11-30): passing

Owner approval of 2026-11-30 (docs/premise-proofs.md, unit 2, "LedgerCell:
real-build form, and VeriFast narrowed"): VeriFast is kept for what Verus and
Kani do not cover. The ledger conservation (reserve, commit, cancel and
release moving exactly the bytes of a live token) is proved on the product
source by the Verus direct target `local-budget` under `--no-cheating`, so it
is removed from this proof's scope. This is a transfer of scope, not a hidden
failure: the port above did not pass (VeriFast 26.10 loses the value of a
`LedgerCell` field when it rebuilds a `MemoryBudget` value, in
`MemoryBudget::new` and in `MemoryBudget_share_full`), and its minimal probes
are local under `target/verification/i16/unit2/dec/vf/` (`mini`, `mini2`,
`exp` to `exp4`); the ported proof is in the Git history (`bda28dd`,
`tools/verifast/proofs/budget/verified/budget.rs`).

| Item | Now |
| --- | --- |
| `src/budget.rs`, verified side | the desugared product with 8 edits, each putting calls of the then-unsafe `LedgerCell::get`/`set` into an `unsafe` block (`occupied`, `reserved`, `available`, `reserve`, `release` twice, `commit`, the `Reservation` `Drop`); no annotation; every function `skipped-specless`. The `release` signature, the `reserve` lifetime and the `Charge`/`Accounting` call sites are unchanged product text |
| `src/budget/ledger_cell.rs` | new pin; two dropped ranges (the `cfg(all(kani, not(verus_keep_ghost)))` Kani module and the Verus form); `new`, `get`, `set` verified as before |
| subset root | the harness `retained_charge_round_trip` removed |
| verified | `budget_numeric::{pending, reserve, credit, retire}`, `bounded::{wrapping_add, wrapping_sub, wrapping_mul}`, `LedgerCell::{new, get, set}`: 120 statements |
| not claimed any more | the ledger predicates, the token fractions and every value postcondition of the `MemoryBudget` methods, including `MemoryBudget::new` (`occupied` 0, `available` the limit). That one is claimed by the Verus target (`new` ensures `r.fresh(..)`) |

The real-build `LedgerCell` is now the basis of four certificate rows through
actual-Rust Kani over every `usize` (premise-proofs, unit 2); the VeriFast
specifications of `new`, `get` and `set` stay as supplementary evidence over
the trusted `Cell` overlay, and their postcondition lines are pinned by
`scripts/ledger_cell_spec.py` to the same clauses.

**The two `Drop` bodies.** Tried: a functional specification of the
`Reservation` `Drop` body (the value clause of its pinned Verus model). VeriFast
checks a `Drop::drop` specification against the prototype of `Drop::drop`,
whose precondition is the type's `own` predicate, and the points-to and the
no-wrap fact the clause needs are not in an `own` predicate without the
ledger. Minimal reproduction: [`tools/verifast/repro/drop-functional-spec.rs`](../../tools/verifast/repro/drop-functional-spec.rs)
(`No matching heap chunks: Reservation_budget<'a>(self, _)`, "Function
prototype implementation check"). With the ledger in the predicates it is the
conservation proof above, which stops at the struct rebuild; that route was
not tried again. Both `Drop` bodies keep the basis `pinned-drop-model`.

Trusted overlay: the `Cell` items are still used (by `LedgerCell`); the
weakened `mem::forget`, `upcast_usize` and `shared_ref_param_initialized` stay
in the shared patch but are no longer used by the budget proof.

Controls ([`controls.json`](../../tools/verifast/proofs/budget/controls.json)),
all 9 rejected:

| Control | Mutation | Rejected by |
| --- | --- | --- |
| `verifast-ledger-cell-get-off-by-one` | `get` specified to return the value plus one | VeriFast |
| `verifast-ledger-cell-set-stores-zero` | `set` stores 0 | VeriFast, refinement checker, edit list |
| `verifast-credit-spec-unconditional` | `credit` specified as `current + bytes` also where it wraps | VeriFast |
| `refinement-release-retire-swapped` | the specless `release` credits `occupied` | refinement checker, edit list |
| `refinement-accounting-release-zero` | `Accounting::release` releases 0 bytes | refinement checker, edit list |
| `strip-non-comment-edit` | `#[inline(never)]` in the annotations-only `budget_numeric.rs` | comment-strip check, refinement checker |
| `mir-desugar-changes-behaviour` | the desugared side credits 0 bytes in `Drop for Reservation` | MIR comparison |
| `autotrait-probe-detects-a-sync-type` | the probe asserts `Error` is not `Sync` | auto-trait probe |
| `identity-product-changed` | one character added to a copy of `src/budget.rs` | identity check |

The earlier conservation controls (`verifast-release-without-charge`,
`verifast-commit-adds-one-byte`, `verifast-ledger-invariant-changed`) tested
the removed scope and are removed with it; their counterparts are the
`local-budget` controls in premise-proofs ("Ledger proof with real ghost
parameters", controls).

Run (2026-11-30, working tree of this change, cached archive, fresh unpack):
`python3 tools/verifast/check.py --offline`: all 20 checks passed, 32 s wall;
budget: VeriFast 120 statements, 9 of 9 controls rejected; capacity
unchanged (6 of 6 controls rejected, Kani 4 of 4).

Re-pinned for the concurrent ledger step of the same day (premise-proofs,
unit 2, "Concurrent ledger by a relaxed projection"): `src/budget.rs` gained
cfg-only ghost arguments in the concurrent arms of `Accounting::reserve` and
`Accounting::release`, the cfg-only ghost parameters and specification of
`Accounting::release`, `verus_verify` on `Accounting` and the spec function
`Accounting::charged_by` in the `verus!` block. The pin, the three affected
dropped ranges (the `verus!` block and the two concurrent arms) and the
verified side (the same 8 edits) were renewed; no check, edit kind or control
changed. `check.py --proof budget` passes (all 11 checks, 9 of 9 controls).

### Effort to extend, and the owner decision

Written before the scope narrowing above; item 4 below describes the
conservation proof that was then in scope. These are estimates, not
measurements.

| Target | Blocker | Estimate |
| --- | --- | --- |
| The seven bare-count sites | `Accounting<'a>` (enum with a lifetime) cannot be specified in VeriFast 26.10; each site also needs its owner's predicate to carry `Charge_valid` | blocked on VeriFast; after that, per site the owner's proof below |
| Box (94 rows) | `storage::allocate`/`deallocate` take `Accounting<'_>`; Box needs a semantic type with its policy, allocation and retained charge, and has about 30 closures to rewrite | blocked; then weeks |
| Owners of units 1, 4, 5, 3, 6 (Vec/Buffer/InitSlot, VecDeque, hash table, B-tree, Rc/Arc) | each is a container proof of the size of VeriFast's own `RawVec`/`Vec` proofs (thousands of lines), with the closure rewrites counted in the spikes, the B-tree edge-pointer limitation, and for Rc/Arc relaxed atomics | months of work in total; not an incremental extension of this probe |
| String/UTF-8 (unit 9) | VeriFast ships `str` and UTF-8 fixpoints; `String` sits on the Vec owner | weeks after the Vec owner |

To make VeriFast a basis for any row, the owner would decide to trust:

1. The subset crates: the product crate is never verified as a whole; the
   cuts, the stand-in `TryClone`, the negative impls and the harness are
   reviewed boundaries, connected to `src/` by sha256 pins, the comment
   strip, the edit list, the MIR comparison and the auto-trait probe.
2. The rewrites and the refinement checker: it does not compare unwind paths
   or storage liveness, and the MIR comparison of the desugared impl headers
   is textual.
3. The trusted overlay: the `Cell` specifications, the weakened
   `mem::forget`, `upcast_usize`, and the aliasing axiom
   `shared_ref_param_initialized`, in addition to the Capacity items and
   VeriFast's own std specifications, MIR exporter and nightly compiler.
4. That this probe does not close unit 2's premise: the ledger half
   (conservation inside the ledger) is verified here, the owner half (every
   bare-count release site holds a retained charge of exactly its bytes) is
   not, and no VeriFast result can currently reach those sites.

## Scaling limits found in the evaluation spikes

- Closures need a rewrite each. VeriFast 26.10 cannot verify a closure
  passed to `map_err` (and similar combinators) without a spec for the
  combinator and the closure; the pilot rewrote the one closure in
  `layout::array` and connected it with the refinement checker. A lexical
  count of closure expressions in product files (excluding `*proofs.rs`;
  `|` after `(`, `,`, `=` or `move`; approximate, not a verified number)
  gives 141 in `collections/btree_map`, 53 in `vec`, 30 in `boxed`, 27 in
  `shared`, 24 in `collections/hash_map`, 18 in `deque`, 17 in
  `collections/hash_set`, 1 in `layout`, 0 in `capacity` and `arithmetic`.
- Subset crates only. On the whole product crate (annotated copy against
  the unchanged crate) the refinement checker stopped with the internal
  error `Failure("TODO: Dynamic")`, an unsupported construct, so each area
  needs its own subset root and cut, and each cut is a reviewed boundary.
- Specless functions cannot simply be included. Without
  `-skip_specless_fns`, VeriFast rejects the Capacity subset at
  `src/arithmetic.rs` ("Expressing shared ownership of an enum value is not
  yet supported"), so the skipped functions stay unchecked rather than
  checked against their generated safety specification.
- Structural rewrites. Each construct VeriFast does not support needs a
  rewrite of the verified side, and each rewrite is another
  refinement-checker obligation whose unwind paths are not compared.
- B-tree edges. In the B-tree spike, `node::edge`/`child` (pointer to the
  `edges` array of a `Branch` reached through a `Leaf` pointer) failed with
  `Pointer may be out of bounds (Cannot prove pointer_within_limits(ptr_add_(last_field_ptr(..)..)))`:
  VeriFast could not relate the address of the trailing array field reached
  through the cast to the bounds of the allocation. The spike did not
  resolve it; the B-tree edge reads are not covered.
- Enums with a lifetime argument. A function with a parameter of such an
  enum (`Accounting<'a>`, `&E<'a>`) cannot be given a specification
  (`Lifetime arguments are not yet supported here`), so it can only be
  skipped (budget probe, step 2).
- `Drop` impls with elided lifetimes. VeriFast rejects `impl Drop for
  T<'_>`; the refinement checker rejects renaming the impl header. The
  budget probe connects the renaming by a MIR comparison instead.
- Calls of `&self` methods on `self` from a safe method need the aliasing
  axiom above; calls of lifetime-generic functions inside a verified body
  are instantiated at `'static`.
