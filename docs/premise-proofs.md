# Proving the stated premises of the source certificate

Issue [#16](https://github.com/shim9610/jzap-std/issues/16). Status: in
progress; the certificate reports `complete=false` and its CI stage fails until
every row below is proved (user decision, 2026-11-26). The branch is merged
only when the certificate is complete.

## Rule

A certificate row binds one product site (an owner write, a constructor field,
an unsafe block or a modular call) to a verified contract. The contract proves
its conclusion under its `requires`. A row is `solver-and-source-connected`
only when `scripts/premise_status.py` records how that premise is established
at the site:

| Basis | Meaning |
| --- | --- |
| `no-premise` | The contract has no `requires` |
| `state-invariant` | The premise is the invariant of a closed state type: private fields, every constructor establishes it and every transition preserves it, verified on the product methods |
| `verified-caller` | Every product call is made by a function verified on the product source that establishes the premise |
| `direct-source` | The site is inside a product function with its own verified specification |

Two further bases were put to the owner on 2026-11-26 and approved. They are
reported under their own names and are never merged into the four above:

| Basis | Meaning |
| --- | --- |
| `instantiated-kani` | The premise is an invariant shown by actual-Rust Kani harnesses over every machine word for named instantiations (a zero-sized element for whole methods; sized elements for the pointer-free capacity paths), each assuming only that invariant on entry, together with an inductive closure: every constructor establishes it, every writer preserves it, and the set of writers is pinned by the scanner. It is not a solver proof for every `T`; the instantiations are listed with the row |
| `trust-boundary` | The premise is exactly one item of the fixed list under "Trust boundary" below and nothing inside the library can establish it. A reason outside that list is not accepted |

Both are implemented in `scripts/premise_status.py` (step 9 below):
`instantiated-kani` is accepted for a contract only while
`scripts/owner_closure.py` reports its owner closed, its maintained `requires`
is exactly the owner invariant (plus `call_requires`) and every bound row is in
a function of the owner generic in its element type; the certificate fails
otherwise. The certificate reports the two bases under their own names and
counts; their rows do not block completion. The per-method form
`instantiated-kani@method` (2026-11-30) is a separate basis with its own
acceptance condition ("Per-method instantiated Kani" below); its rows are not
counted under `instantiated-kani`.

### Extended acceptance and storage validity (approved by the owner on 2026-11-28)

Two rule changes were proposed for unit 7 and approved by the owner on
2026-11-28 ("승인"). They are reported under their own name and are never
merged into `instantiated-kani` or any other basis.

**B. Storage validity.** The storage premise `raw_valid(s)` of the maintained
models (`tools/memory-proof/storage.verus.rs`: a non-null, aligned base, a size
that is a multiple of the alignment, `cap * size <= isize::MAX` and no address
wrap) is split into:

1. the fixed trust-boundary item "a successful allocation or reallocation
   returns storage valid for the requested layout" (the allocator), together
   with item 1 of the list (the compiler: alignment is a power of two and the
   size of a type is a multiple of its alignment);
2. the *pairing* of the owner's pointer with its capacity: the pointer is the
   one returned by the allocation of `layout::array::<T>(cap)`, or it is
   `NonNull::dangling()` when `cap == 0` or `T` is zero-sized.

In the models, (2) is the spec `paired_storage(s, cap, size)` and (1) is the
definition `from_allocation(s)` (the documented result of a successful
allocation; the claim that the allocator's pointer satisfies it is the trust
item, as for `raw_valid` before); the proved lemma `paired_raw` derives
`raw_valid(s)` from (1), (2) and the byte bound of the owner invariant. (The
composition runs with `--no-cheating`, so there is no axiom.) (2) is
proved as part of the owner closure, reading the pointer only through reviewed
getters (`Vec::as_ptr`, `VecDeque::probe_ptr`). What that proves, and for which
instantiations, is recorded with the closure (unit 7, step B): at `T = ()` the
pointer of every reachable owner is the dangling pointer; on the sized capacity
paths, which run with the storage functions stubbed, the pointer is the one the
stub returned for exactly `layout::array::<T>(cap)` (or dangling at `cap == 0`).
It is not a statement about the real allocator beyond item (1).

**A. Extended acceptance (`instantiated-kani+local`).** A contract has this
basis only when `scripts/premise_status.py` (`check_instantiated`) establishes
all of the following; otherwise it stays `premise-stated-not-proved`.

1. *Owner.* The contract names an owner of `scripts/owner_closure.py` (or a
   wrapper of one), and the report has that owner (and the wrapper) closed,
   with the pairing invariant of B in its closure.
2. *Exact split.* The compacted maintained `requires` is a list of conjuncts,
   each of which is exactly one of: (i) one accepted text form of the closed
   owner invariant under the contract's word mapping (at most once); (ii) the
   storage text `paired_storage({s},{cap},size)` of B under the same mapping (at
   most once); (iii) a local fact listed for the contract. Every listed local
   fact occurs exactly once; any other conjunct refuses the contract.
3. *Discharge.* Every local fact is discharged at every bound row by one of:
   - *verified caller*: every product call of the contract's product function
     in the owner's or wrapper's non-proof files (a pinned call table, checked
     against the files and valid only for their reviewed sha256) is inside a
     product function that has a maintained caller which is verified (in the
     certificate's verified set), whose whole product body is pinned and
     matches, whose maintained text reaches the contract (directly or through
     other maintained callers, pinned call lists), and which is itself
     accepted under this rule. Verus then proves the whole `requires` at that
     call from the caller's own `requires`;
   - *actual-Rust Kani*: a harness registered in a group the certificate runs,
     admissible by the rules of `owner_closure.py` (its owner from a pinned
     fixture helper, no other assumption), runs the real product function that
     holds the row from an arbitrary closed owner, with the product callee at
     the row replaced by a precondition stub (`-Z stubbing`) whose pinned
     assertion is the fact, and that harness verifies. A text match of a guard
     alone is not a discharge.
4. *Rows.* Every bound row is in a non-proof file of the owner or wrapper,
   inside a function of the contract's pinned function list.
5. *Report.* The rows are reported as `instantiated-kani+local` with the owner
   instantiations and the instantiation of each Kani discharge; the certificate
   counts them separately and they do not block completion.

Trusted, and stated with every such row: the correspondence of a maintained
caller to its pinned product body is a text comparison, not a solver proof of
Rust semantics (as for every maintained caller); the precondition stub is
compared to its pinned text; items (1) of B and the compiler item.

### Trust conjuncts beside an owner invariant (approved by the owner on 2026-11-29)

**C. `instantiated-kani+trust`.** Approved by the owner on 2026-11-29
("추천대로"). It is reported under its own name and never merged into
`instantiated-kani`, `instantiated-kani+local` or `trust-boundary`. A contract
has this basis only when `scripts/local_acceptance.py` (`check`) establishes
conditions (1), (3), (4) and (5) of rule A for it, with (2) extended:

2'. *Exact split.* Every conjunct of the compacted maintained `requires` is
   exactly one of (i), (ii) and (iii) of rule A, or (iv) a trust conjunct
   listed for the contract. Each listed trust conjunct names exactly one item
   of the fixed list under "Trust boundary" and occurs exactly once; a listed
   item outside that list, a conjunct that is not exactly a listed text, and a
   listed conjunct that is missing each refuse the contract. At least one
   conjunct is (i).

The only item admitted by this approval is "the compiler, `core` and `alloc`
behave as documented, including the validity of safe references and slices".
A conjunct may be listed under it only when it states, of a safe slice that the
product function holds in a field or receives as an argument, its validity as
storage (`raw_valid`), its length, its element layout (the same `T` as the
destination) or its disjointness from a `&mut` storage. A local fact that a
guard inside the same function establishes (such as `0<len` in `Scratch::pop`)
is not a trust conjunct and is not covered by this rule. The rule does not
change the condition that the owner, or the owner and wrapper, are closed.

Trusted and stated with every such row: the trust item, in addition to what
rule A states.

### Guarded store (approved by the owner on 2026-11-29)

**D. `guarded-store`.** Approved by the owner on 2026-11-29 ("가로 하자"). It is
a disposition of one owner-closure site, reported under its own name and
never merged into `instantiated-kani`, `instantiated-kani+local`,
`instantiated-kani+trust`, `trust-boundary` or a harness. `scripts/owner_closure.py`
accepts a site as `guarded-store` only when it is listed in the pinned table
`scripts/guarded_store.py` `SITES` (which holds exactly one site:
`guard.owner.len = Checked::new(next)` in `Scratch::try_resize_with_init`,
`src/scratch.rs`) and `guarded_store.check` establishes all of:

1. *Immutable bound.* The bound of the owner invariant (`capacity()`) is a
   getter whose whole definition is pinned and reads one field (`storage`).
   In every non-proof file that can name the field (the owner's module and its
   children; the field is private and those files include only proof files),
   the field occurs only in the struct, in the one constructor literal, and as
   the receiver of a method of a pinned list that cannot replace or shorten
   it (`len`, `as_ptr`, `as_mut_ptr`, `get_mut`, `get_unchecked`); the scanner
   inventory has no assignment, mutable borrow or pattern binding of it.
2. *Dominating admission.* In a structural parse of the function body (whose
   comment-stripped text is pinned by sha256), the body is a straight sequence
   of top-level statements, and one of them, before the loop, is exactly the
   expression statement `geometry::admitted_end(0, new_len, self.capacity())
   .ok_or(..)?;`, which returns early unless the admission is `Some`. The
   bound name `new_len` is an immutable parameter (no `mut` in the signature)
   and is never assigned or mutably borrowed in the body; the owner is `self`,
   moved into an immutable guard binding whose `owner` field is never assigned.
   No statement before the admission contains the store, a loop or a label.
3. *Loop guard and value.* The store is a top-level statement of the body of
   the loop `while guard.owner.len() < new_len { .. }`, which is a top-level
   statement after the admission. The loop body begins with
   `let index = guard.owner.len();` and
   `let next = geometry::initialized_next(index, new_len);`; `index` and
   `next` are not reassigned; the store is the last statement of the loop body
   and the only write of the length in the function.
4. *Arithmetic, solver-proved on the product kernels.* The pinned
   `verus_spec` texts of `geometry::admitted_end` and
   `geometry::initialized_next` (`src/slice/geometry.rs`) are verified by the
   direct Verus target `scratch-slice`, and the maintained function
   `guarded_store_step` in its entry (`tools/direct-verus/scratch-slice.rs`,
   pinned) calls both product kernels and proves, for every word, that
   `admitted_end(0, new_len, cap) == Some(_)` and `index < new_len` give
   `initialized_next(index, new_len) == index + 1 <= new_len <= cap`.
5. *Scope.* Only the sites of the pinned table. Every other write and
   constructor of the owner still needs its own harness.

Trusted and stated with the site: the structural parse is of the pinned
source text, not of MIR; the correspondence of the parsed statements to Rust
semantics is the documented semantics of `?`, `while` and immutable bindings
(compiler item of the fixed trust boundary).

### Whole-method closure of `Vec<u8>` on stubbed storage (approved by the owner on 2026-11-29)

**E. `instantiated-kani@u8-stubbed`.** Approved by the owner on 2026-11-29
("추천대로") for unit 9 (String). It is an instantiation of its own: it is
reported under this name and never merged into the `T = ()` closure, into
`instantiated-kani`, `instantiated-kani+local`, `instantiated-kani+trust`,
`guarded-store` or `trust-boundary`.

1. *Instantiation.* The owner `Vec<u8, P, L>` (and the wrapper String over
   it) is closed by actual-Rust Kani harnesses that run whole product
   methods at `u8` over every word of the owner, with the storage functions
   and the memory operations the methods use replaced by harness-only stubs
   (`-Z stubbing`, in modules compiled only under `--cfg jzap_closure_stubs`,
   as for the sized capacity paths). The stubbed functions are the
   allocator (`storage::allocate`), `storage::reallocate`,
   `storage::deallocate`, and the memory operations of the methods
   (`core::ptr::copy_nonoverlapping`, `core::ptr::copy`,
   `core::ptr::write_bytes`, element reads and writes through `as_mut_ptr`,
   pointer offsets, and the like).
2. *Stub obligations.* The stubs record the one live allocation (address,
   size) and assert that every access range lies inside the recorded
   allocation, that `reallocate` and `deallocate` are given exactly that
   allocation, and that no access follows a deallocation. The stub texts are
   pinned in the scripts.
3. *Trust.* The stubs rest only on the trust items "a successful allocation
   or reallocation returns storage valid for the requested layout" and "the
   compiler, `core` and `alloc` behave as documented".
4. *Controls*, each detected: an access range off by one in a stub; a stub
   that skips its bounds assertion; a defect injected in a `Vec<u8>` method;
   a closure-table control (a site left uncovered leaves String not closed).
5. *Scope.* Only `Vec<u8>` and the String wrapper. Everything rules A to D
   state is unchanged.

Status: not applied. The first feasibility runs (unit 9, "Rule E: stopped at
the first probes") found that Kani refuses a safe reference built on the
stubbed storage, which the String methods need; see there.

### Verification-only ghost state (approved by the owner on 2026-11-29)

**F. Ghost fields and ghost state under the Verus cfg.** Approved by the owner
on 2026-11-29 for unit 2. Ghost (verification-only) fields and ghost state may
be added to product types and functions only when they exist solely under the
Verus verification cfg (`verus_keep_ghost`, as the existing
`cfg_attr(verus_keep_ghost, ...)` specifications do) and therefore vanish from
every real build. The owner's reasoning: such additions are like comments and
are acceptable as long as the built binaries do not change.

1. *Form.* Only items, fields, parameters, attributes and blocks that are
   compiled solely under `cfg(verus_keep_ghost)` or
   `cfg_attr(verus_keep_ghost, ...)`: ghost or tracked fields, ghost or
   tracked parameters, `proof!` blocks, specifications and spec or proof
   functions.
2. *Acceptance.* Every product file touched passes the machine-code identity
   check: `tools/perf-audit/codegen_diff.py` on builds with
   `RUSTFLAGS="-C symbol-mangling-version=v0"` of `deque`,
   `jzap-throughput-analysis`, `string`, `binary_heap` and `scratch_slice`,
   in build directories of equal path length, with 0 differing function
   bodies, plus a byte-identical rebuild in the same directory. The normal
   `cargo build` and `cargo test` are unaffected.
3. *Still forbidden.* Runtime checks, clamps, refusal branches, reordering,
   and any change visible in a build without `verus_keep_ghost` (a new
   non-ghost field, type, parameter or call).
4. *Scope.* The rule permits the additions; it is not a basis. A premise
   proved with ghost state is reported under the basis its proof meets, and
   the trusted specifications it needs are listed with the row. (Item 4 was
   written by an earlier agent; confirmed by the owner on 2026-11-30.)

Status: applied in `03819df` to the local ledger (unit 2, "Ledger proof with
real ghost parameters"): cfg-only ghost parameters and arguments, `proof!`
blocks and specifications; the five executables are byte-identical. The first
probe (unit 2, "Verus ghost-state probe") had stopped before any product file
was touched.

### Ledger cell wrapper (approved by the owner on 2026-11-29)

Approved by the owner on 2026-11-29 for unit 2 ("해봐 바이너리 안바뀌나보게",
"try it, to see whether the binary changes"). It is an exception for this
unit, separate from rule F: unlike rule F, it changes product source that every
build compiles.

1. *Change.* The two ledger words of `MemoryBudget` (`occupied`, `available`)
   become a crate-private wrapper `LedgerCell` (`src/budget/ledger_cell.rs`)
   that in every build is a `#[repr(transparent)]` `Cell<usize>` with
   `#[inline]` `new`, `get` and `set` forwarding to it and a `Debug` that
   prints the inner `Cell`. No public API, no new runtime check or branch.
   Under the Verus cfg only (`verus_keep_ghost`), `get` and `set` may take a
   tracked permission, so that the ledger can carry tracked tokens.
2. *Condition.* The built binaries do not change: the machine-code identity
   check of rule F (2), and the `Debug` output and auto traits of
   `MemoryBudget` unchanged.
3. *Trusted fact.* Exactly one, under the trust item "the compiler, `core`
   and `alloc` behave as documented": `core::cell::Cell<usize>` behaves as
   documented: `Cell::new(v)` holds `v`, `get` returns the value of the last
   `set` (or of `new`), and `Cell` is `!Sync`, so the value is only read and
   written from one thread. It is stated where the verification build uses
   it and nowhere else.
4. *Scope.* Only the two `MemoryBudget` words. It is not a basis; a premise
   proved with it is reported under the basis its proof meets, with the
   trusted fact listed.

Status: step 1 (the wrapper, no specification) applied in `fff97e3` and
byte-identical; the Verus specification was not added, because the ledger
design stops at the two `Drop` impls (unit 2, "Ledger cell wrapper"). Step 2 (the Verus form over a vstd `PCell` with the
ghost ledger as a cfg-only parameter) applied in `03819df` (unit 2, "Ledger
proof with real ghost parameters"), byte-identical.

Since the second owner approval of 2026-11-30 (unit 2, "LedgerCell: real-build
form, and VeriFast narrowed"), the correspondence of item 3 is no longer
trusted for `new`, `get`, `set` and the real-build `Debug` body: actual-Rust
Kani harnesses prove the real-build bodies over every `usize` against the
clauses the Verus form assumes, and `scripts/ledger_cell_spec.py` pins both
sides. What Kani itself trusts (its model of `core`, CBMC) is the Kani
boundary of the basis `instantiated-kani@method` ("Per-method instantiated
Kani" below).

### Pinned Drop model (approved by the owner on 2026-11-30)

**`pinned-drop-model`.** Approved by the owner on 2026-11-30 ("해") for unit 2.
A row has this basis when it is in a `Drop` body, or in the verified model of
that body, and all three hold:

1. the `Drop` body is the pinned text checked by `scripts/pinned_drop.py`
   (SHA-256 pins of the `fn drop` item and of the model impl, and the two
   bodies equal token for token once the `#[cfg(verus_keep_ghost)]`
   arguments and `proof!` statements are removed);
2. the model, with those token-identical statements, is verified under
   `--no-cheating` (the direct target `local-budget`);
3. the trusted fact, a compiler item ("the compiler, `core` and `alloc`
   behave as documented"): Rust runs `drop` at most once per value, with its
   fields intact, and not after `mem::forget`.

The basis is reported under its own name and count; it is not merged into
`direct-source` or any other basis, and it does not block completion. What it
does not establish: the model's own `requires` (a ghost token of exactly the
value's bytes held in the ledger) is a premise of whoever drops the value, as
the `requires` of a `direct-source` function is a premise of its callers. A
contract whose every product caller is verified on the product source or is
such a `Drop` body (the wrapping site of `budget_numeric::credit`) also has
this basis. Implemented in `scripts/premise_status.py` (`PINNED_DROP`,
`check_verified_callers`, `check_row_bases`).

**Row bases.** The certificate records a disposition per contract. A contract
whose rows do not all meet one basis lists, in `premise_status.ROW_BASES`, the
functions whose rows do (file, impl, function, basis); every other row of the
contract keeps the contract's status, `premise-stated-not-proved`. A listed
`direct-source` function must carry its own `verus_spec` under `verus_verify`
with no `external`/`assume_specification` marker, a listed `pinned-drop-model`
function must be a pinned `Drop` body or its verified model, and a row gets its
basis only while the target `direct:local-budget` is in the verified set;
`check_row_bases` refuses the table otherwise. Applied on 2026-11-30 to the
four ledger contracts (unit 2, "Owner decisions of 2026-11-30").

### Relaxed projection (approved by the owner on 2026-11-30)

**`relaxed-projection`.** Approved by the owner on 2026-11-30 for unit 2, as
the trusted fact of the concurrent ledger, exactly and only:

> For the single location `ConcurrentMemoryBudget::used`, each
> `compare_exchange` and `fetch_sub` (`Relaxed`) is an atomic
> read-modify-write that reads its immediate predecessor in that location's
> modification order. This holds for every memory ordering. `load(Relaxed)`
> gets a weak specification: its result is related to no ghost state.

Nothing else of vstd's sequentially consistent atomic model may be relied
on. A row has this basis when it is in the crate-private wrapper of that word,
`LedgerAtomic` (`src/budget/concurrent/ledger_atomic.rs`), which is the single
trusted projection: in every real build an `AtomicUsize` (the loom type under
`jzap_loom`) with `new`, `load`, `compare_exchange` and `fetch_sub`, all
`Relaxed`; in the Verus build a vstd `PAtomicUsize` in an `AtomicInvariant`.
Two conditions, both checked by `scripts/ledger_atomic_spec.py`:

1. no data is published through `used`: `src/budget/concurrent.rs` reaches
   the word only through the wrapper's three operations (and its two
   constructors), and neither file names another atomic type, an ordering
   other than the wrapper's `Relaxed`, or a fence;
2. the specification of `load` has no postcondition, so the value it returns
   is related to no ghost state.

The check also pins the real-build wrapper text, the Verus form's operations,
their `requires`/`ensures` and the invariant predicate. The basis is reported
under its own name and count, separate from every solver basis, and does not
block completion. It is to be replaced by a solver proof when Verus supports
memory orderings. Implemented in `scripts/premise_status.py` (`RELAXED`,
`ROW_BASES`, `ROW_TARGETS`: a row gets it only while the direct target
`concurrent-budget` is verified).

### Per-method instantiated Kani (approved by the owner on 2026-11-30)

**`instantiated-kani@method`.** Chosen by the owner on 2026-11-30 for the four
real-build `LedgerCell` rows of unit 2. Extended by the owner on 2026-11-30
(third set of decisions on charge ownership) to admit exactly two more
methods, `OwnedBudget::budget` and `OwnedConcurrentBudget::budget`
(`src/budget/owned.rs`), in the same way: their determinism specification and
harness names pinned by `scripts/policy_spec.py`, every input a `kani::any()`
with no `kani::assume`, and the body-mutation control `owned-budget-changed`
(the real `OwnedBudget::budget` returns `Accounting::Unmetered` in a copy and
its harness fails) detected in the `budget-native` summary. Conditions 1 to 4
below read, for these two methods, `src/budget/owned.rs`, the types
`OwnedBudget` and `OwnedConcurrentBudget`, `scripts/policy_spec.py` and that
control in place of the `LedgerCell` file, type, pin and control. It is a different form of evidence
from `instantiated-kani`: no owner invariant and no inductive closure, and
`scripts/owner_closure.py` is not consulted. The basis is reported under its
own name and count; it is never merged into `instantiated-kani` or any other
basis, and it does not block completion. A row has it only when all of the
following hold (`scripts/premise_status.py`, `METHOD_KANI`, `ROW_KANI`,
`row_basis`, `check_row_bases`):

1. the row is in a method listed for this basis in `ROW_BASES`, of the type and
   file named in `ROW_KANI` (`LedgerCell`, `src/budget/ledger_cell.rs`), and
   that method has a pinned clause in `scripts/ledger_cell_spec.py`; for
   `Debug::fmt` only the real-build body;
2. each method's actual-Rust Kani harness (the `ROW_KANI` harnesses, equal to
   the harnesses pinned by `ledger_cell_spec.py`) is in the verified set, and
   runs over every input of the listed instantiation (`Cell<usize>`, every
   `usize`): every input a `kani::any()` and no `kani::assume`, checked by the
   pin;
3. the specification of each harness is pinned by `ledger_cell_spec.py`
   against the clause the Verus form assumes (the `requires`/`ensures` text,
   the ghost definitions it names, the Kani assertions and the real-build
   bodies);
4. the body-mutation control of `ROW_KANI` (`ledger-cell-get-changed`: the
   real `get` returns `self.0.get() ^ 1` in a copy and
   `ledger_cell_new_holds_every_word` fails), the control pinned in
   `ledger_cell_spec.CONTROL`, is detected in the `budget-native` summary
   (`kani-control:ledger-cell-get-changed` in the certificate's verified set).

`check_row_bases` refuses the table when a listed row is outside `ROW_KANI`,
names another type, has no pinned clause, or when `ROW_KANI` names another
control; it also refuses `instantiated-kani` as a row basis. Trusted: Kani's
own boundary (its model of `core`, CBMC). It is not a solver proof for every
`T` and the instantiation is listed in the certificate
(`row_bases.instantiated_kani_method_rows`).

### Pinned ownership induction (approved by the owner on 2026-11-30)

**`pinned-ownership-induction`.** Approved by the owner on 2026-11-30 for the
charge-ownership premise; conditions (b) and (c), the trusted facts and the
completion effect revised by the owner on 2026-11-30 (unit 2, "Charge
ownership: owner decisions of 2026-11-30, third set", and the fourth set on
the completion effect). The basis covers the
charge-ownership premise of the four credit contracts of unit 2
(`allocation_credit`, `reallocation_credit`, `released_credit`,
`transferred_credit`). It is reported under its own name and count and is
never merged into `direct-source`, `verified-caller`, `pinned-drop-model`,
`relaxed-projection`, any form of `instantiated-kani`, `trust-boundary` or
any other basis. It is not a solver proof: it combines a solver-verified
ledger, a scanner-pinned induction over the writers of the ledger words and
of an owner's charge fields with actual-Rust Kani harnesses for the listed
instantiations, and named trusted facts.

*What it justifies.* At a row of an owner's allocation, transfer or release
(a call of `storage::allocate`, `storage::reallocate`,
`storage::deallocate`, `Accounting::release`, the commit and `retain` of a
std adoption, the construction of an allocation guard, or a constructor
field naming the charge), the verification build passes
`#[cfg(verus_keep_ghost)]` arguments `Tracked::assume_new()` for the ledger
ghost `g` and for the charge token, because the site is not verified. The
basis states that these two ghost values exist in the real execution: `g`
is a ledger ghost with `wf(g)` for the ledger the owner's policy names, and
the token is a live charge token of exactly the bytes the site names.

A row has the basis only when the checker of the basis (a scanner in the
manner of `scripts/owner_closure.py`, wired into
`scripts/premise_status.py` and the certificate's obligation table)
establishes all of (a), (b) and (c) for it, and its contract is one of the
four above.

**(a) Ledger state.** The set of product sites that write the ledger words
is pinned and consists only of verified ledger functions:

1. `MemoryBudget::occupied` and `MemoryBudget::available` (`LedgerCell`) are
   written only by `LedgerCell::set` calls inside `MemoryBudget::reserve`,
   `MemoryBudget::release` and `Reservation::commit` (`direct-source`, target
   `local-budget`) and inside the `Reservation` and `Charge` `Drop` bodies
   (`pinned-drop-model`), and created only by `MemoryBudget::new`
   (`direct-source`);
2. `ConcurrentMemoryBudget::used` (`LedgerAtomic`) is written only by the
   wrapper's `compare_exchange` and `fetch_sub` inside the verified
   `ConcurrentMemoryBudget::reserve` and `release` (target
   `concurrent-budget`), under the trusted fact of `relaxed-projection`, and
   created only by `ConcurrentMemoryBudget::new`;
3. no other site names these fields, takes them by `&mut`, binds them in a
   pattern, replaces or swaps them.

The writer-site induction pinned by a scanner was accepted as a separate
basis on 2026-11-26 (AGENTS.md); here it gives: every real-build ledger
state is reached from a verified constructor by verified transitions, each
called under its `requires`, so the ledger invariant `wf` holds at every
call, provided the token premises of those transitions hold, which is what
(b) supplies. The correspondence of the real-build `LedgerCell` to its
Verus form is `instantiated-kani@method` (Kani over every `usize`), stated
with the row.

**(b) Charge invariant (revised by the owner on 2026-11-30, third set).**
The token part is not checked by a text pattern alone. For each owner type
of the pilot, the fields that name its charge are an owner invariant proved
in the manner of the `instantiated-kani` owner closure
(`scripts/owner_closure.py`): a scanner-pinned writer set, actual-Rust Kani
harnesses on the real product functions, and an inductive closure. The
owner types and their charge fields are:

| Owner | Charge fields | Bytes of the charge |
| --- | --- | --- |
| `Box<T, P>` (`src/boxed.rs`; also `Box<[T], P>`, `Box<str, P>` and the other unsized forms) | `ptr`, `policy` | `Layout::for_value(*ptr).size()` |
| `Buffer<T, P>` (`src/boxed/buffer.rs`) | `ptr`, `layout`, `policy` | `layout.size()` |
| the Box slice `IntoIter<T, P>` (`src/boxed/slice.rs`) | `ptr`, `layout`, `policy` | `layout.size()` |
| `AllocationGuard` (`src/boxed.rs`) | `.0`, `.1`, `.2` | `.1.size()` |
| `CallRelease<P>` (`src/boxed/call.rs`) | `policy`, `bytes` | `bytes` |

The charge invariant of an owner value: the ledger that its policy (for a
guard, its `Accounting`) names holds a committed charge of exactly the
owner's bytes, created for this owner's allocation, and no other live owner
holds that charge. The checker of the basis, `scripts/charge_closure.py`,
wired into `scripts/premise_status.py` and the certificate's obligation
table, establishes for a row:

1. *Writer set.* From the scanner inventory of `scripts/caller_bindings.py`
   (struct literals, assignments, `&mut` borrows and pattern bindings, and
   the protocol calls) it collects every product site, in every non-proof
   file, that writes a charge field of an owner: a struct literal of the
   owner (for the tuple struct `AllocationGuard`, its construction call),
   an assignment to a charge field or to a whole owner (`*self = ..`), a
   `&mut` borrow or pattern binding of a charge field, a call of the
   owner's public `unsafe` constructors (`Box::from_raw_parts` under any
   path; `CallRelease::new` until its removal on 2026-12-01, see
   "Owner decision of 2026-12-01" below), and an extraction of a charge field
   (`Box::into_raw_parts`, `ptr::read` of a charge field). Each site is
   mapped in the pinned table `SITES` to Kani harnesses, to `open` with a
   reason, or to `excluded` (a public `unsafe` entry point or a macro that
   expands at user sites). A site without an entry, an entry without a site,
   or a changed body of a function that holds a mapped site (sha256 of the
   comment-stripped item) refuses the table.
2. *Harnesses.* Actual-Rust Kani harnesses run the real product functions
   with the real ledger (no stub of `storage`, `budget` or the allocator
   calls). For a constructor: on success the ledger's committed bytes grew
   by exactly the new owner's bytes, and the owner's policy names that same
   ledger (`Accounting::same_domain`); on failure the ledger is unchanged.
   For a writer or a transfer: the committed bytes are unchanged, the new
   owner's bytes equal the old one's, and the policy names the same ledger.
   For a release (a `Drop` body, an error path that drops a guard, a
   consuming method that frees): the committed bytes fall by exactly the
   owner's bytes on that ledger. Every harness ends by releasing what it
   built and asserts that the committed bytes are back at their starting
   value. The checker pins each harness body (sha256 of the comment-stripped
   item) and its assertion lines, refuses any `kani::assume` or
   `kani::any_where` in the proof file, requires every input to be a
   `kani::any()` or a value of the listed instantiation, and requires each
   harness to have a `kani::cover!` on its success path that Kani reports
   satisfied. The ledger starts from `MemoryBudget::new(kani::any())` (or
   the concurrent and owning forms) after an arbitrary prior retained
   charge. Instantiations, listed with each row: the element `T = ()` and
   `T = u64` (for slices, the listed lengths; for the slice copy, `[u64; N]`
   arrays of the listed `N`), and the policy types listed with the harness.
3. *Closure.* An owner is closed when every site of its writer set is mapped
   to harnesses that all verified (in the certificate's verified set);
   `open` and `excluded` sites leave it not closed. A row in a function that
   creates the charge and sets the fields in the same function (an
   allocation or a std adoption followed by the owner's construction, with
   the guard that releases on its error path) needs the harnesses of that
   function. A row that consumes the charge of an owner that existed before
   the function (a release, a reallocation, a transfer out of an existing
   owner) needs, in addition, that owner closed.

**(c) Policy determinism (revised by the owner on 2026-11-30, third set).**
`AllocationPolicy::budget` names the same ledger at the allocation and at
the release of one policy value. For `OwnedBudget::budget` and
`OwnedConcurrentBudget::budget` (`src/budget/owned.rs`, both non-generic)
this is `instantiated-kani@method`: actual-Rust Kani harnesses on the real
methods show that two calls on one value, with a ledger transition and a
`try_clone` of the policy between them, return the same `Accounting`
variant with the same pointer (`core::ptr::eq`), equal to `ledger()`; the
specification and harness names are pinned (`scripts/policy_spec.py`) and a
body-mutation control is detected (rule "Per-method instantiated Kani"). The
simple policies (`Budget`, `Unmetered`, `ConcurrentBudget`, and `&P` of
these and of the two owning policies) get the same fact from pinned Kani
harnesses in the same check; they are not `instantiated-kani@method` rows.
`AllocationPolicy` is sealed; the checker pins the list of its `Sealed`
implementations, so the policy set is closed. A row whose policy type has no
such harness does not get the basis.

**Excluded.** Public `unsafe` entry points through which the user hands raw
ownership to the library or takes it out (`Box::from_raw_parts`,
`Box::from_raw`, the `assume_init` functions,
`Box<str>::from_utf8_unchecked`, the `from_bytes_unchecked` functions,
`Vec::from_raw_parts`) and the rows of macros that expand at user sites
(`box_unsize`, `pin_box_unsize`, the downcast macros) are
not covered. (`CallRelease::new` and the `box_call_once` macro rows were in
this list until 2026-12-01; the constructor was removed and the macro now
calls the safe library function `into_call_parts`, see "Owner decision of
2026-12-01" below.) Such a row goes to the fixed trust-boundary list only if it is
exactly one item there ("the caller of a public `unsafe fn` meets its
documented contract"), under the rules of `trust-boundary`; otherwise it
stays `premise-stated-not-proved`. A library call of such a function is a
site of its own in the writer set.

**Controls.** The checker refuses, or the Kani run detects, each in a
recorded control: (1) a new writer of a charge field (refused); (2) a writer
of a ledger word outside the verified functions of (a) (refused); (3) a
construction that sets the charge fields without a committed charge of the
same bytes (the allocation of a constructor made against another
accounting: its harness fails); (4) a release of a different byte count
(its harness fails); (5) a policy changed between allocation and release
(a release made against another accounting: its harness fails); (6) a
harness with a `kani::assume` narrowing its inputs (refused).

**What a row relies on, and completion (owner decision of 2026-11-30,
fourth set).** A row of this basis does not block completion only if
everything it relies on is either guaranteed by Rust itself or proved:

1. guaranteed by Rust itself (compiler items, "the compiler, `core` and
   `alloc` behave as documented"): move semantics (a value of a type that is
   not `Copy` is moved, not duplicated, by safe code, and a moved-from value
   is not dropped); `drop` runs at most once per value, with its fields
   intact, and not after `mem::forget` or inside `ManuallyDrop`; private
   fields are written only inside their module, so the scanner's file set
   holds every writer;
2. proved: the ledger sum by the direct product-source Verus targets
   `local-budget` and `concurrent-budget` under `--no-cheating` (the ledger
   word equals the sum of the live reservation and charge tokens and is at
   most the limit; `reserve`, `commit`, `release` and `storage::deallocate`
   with their token `requires`); the actual-Rust Kani harnesses of (b) and
   (c) under the approved bases, with their own boundary (Kani's model of
   `core` and CBMC); the real-build `LedgerCell` by `instantiated-kani@method`;
   and, for the concurrent ledger word, the approved basis
   `relaxed-projection`; and the contract each row is bound to (one of the
   four credit contracts of `tools/memory-proof/owner-credit.verus.rs`),
   proved over the product local ledger by the direct target
   `ledger-refinement` with its contract predicates pinned to the projection
   (unit 2, "Owner-credit refinement").

The writer sets of (a) and (b) are pinned by the same scanner mechanism that
the existing `instantiated-kani` owner closure uses (the inventory of
`scripts/caller_bindings.py`, read as in `scripts/owner_closure.py`, with
sha256 pins of the mapped items); it is used as that mechanism, with its
stated channel limits (pinned source text and the scanner's channels, not
MIR). The Kani harnesses of (b) cover the listed instantiations only and are
not a solver proof for every `T` or every policy value; the instantiations are
listed with each row.

The projection `tools/memory-proof/owner-credit.verus.rs` is not trusted for
a row: the ledger sum is cited from the direct targets above, and the four
credit contracts the rows are bound to are proved over the product local
ledger by the refinement (owner decision of 2026-11-30, option C). The
refinement covers the local ledger (`MemoryBudget`, as named by
`Budget::Limited` and `OwnedBudget`) only; the concurrent ledger is not
refined, so a row whose listed instantiation names `ConcurrentBudget` or
`OwnedConcurrentBudget` would rely on the unrefined projection. A row that
still needs the projection, or any other check that is not proved (a
check by text pattern alone, outside the scanner mechanism above), does not
get the basis and stays `premise-stated-not-proved`, which blocks completion;
there is no separate non-blocking class for such rows. Rows that get the
basis are reported under its own name and count and do not block
completion. How completion is computed for every other basis is unchanged.

Every other row is `premise-stated-not-proved` and keeps the certificate
incomplete. Baseline at `c9c61b7`, from the binding lists without solvers:
93 connected, 1,078 stated and not proved (1,064 and the 14 String rows),
0 unproved.

## Constraint: a proof does not change the product

Owner instruction, 2026-11-26: the premises are to be proved; the behavior of
the product is not to be changed for the sake of a proof.

- No runtime check, clamp, refusal branch, reordering or new field is added to
  product code to make a premise hold by construction.
- A proof may add what compiles to nothing in a product build: specifications
  under `cfg_attr(verus_keep_ghost, ...)`, ghost and proof blocks, harnesses
  under `cfg(kani)`, maintained proof functions, binding tables and scripts.
- Loop invariants on product loops that exist only under `cfg(kani)`
  (`cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(..))`) were
  put to the owner and approved on 2026-11-26, under the acceptance check
  below.
- Acceptance for a step that touches a product file: the machine code of every
  benchmark executable is identical to the commit before: every function
  body compares equal (`tools/perf-audit/codegen_diff.py` on builds with
  `-C symbol-mangling-version=v0`, so that each monomorphization has its own
  name).
- A premise that cannot be proved under this constraint stays
  `premise-stated-not-proved` and is reported; it is not closed by changing
  the product.

## Trust boundary

These are not proved by this library and are stated wherever a premise rests
on them. They are the boundary the certificate already declares (compiler and
`core`/`alloc` semantics, a valid allocator, safe ownership, public unsafe and
returning callback contracts); a premise that is exactly one of them is not a
library invariant.

- The compiler, `core` and `alloc` behave as documented, including the
  validity of safe references and slices.
- A successful allocation or reallocation returns storage valid for the
  requested layout (`raw_valid` of fresh storage).
- The caller of a public `unsafe fn` meets its documented contract
  (`Vec::from_raw_parts`, `Vec::try_set_len`, `String::from_raw_parts`,
  `String::from_utf8_unchecked` and the like).
- Values adopted from `std` (`alloc::vec::Vec`, `Box<[T]>`, `String`, and the
  `alloc::vec::Vec` that std returns for an `alloc::collections::VecDeque`)
  satisfy the `std` invariants: a value handed over by `std`.
- User callbacks return (they do not panic or abort) and satisfy the stated
  trait laws.
- The operating system and C library calls of the entropy source behave as
  documented (added by the owner on 2026-12-08; unit 5, the seven call blocks
  of `src/collections/hash_map/entropy.rs`).

Underneath the whole list, every proof also assumes that the hardware (CPU,
memory, interconnect) executes the program correctly. A hardware fault such as
a radiation-induced bit flip can break any proved invariant (a length, a
capacity, a pointer, a return address) and lead to undefined behavior; it is
outside what this library can establish or detect. Deployments that must
tolerate such faults (space-grade or long-running high-reliability systems)
need hardware and system measures: ECC memory and
scrubbing, redundant or lockstep processors, watchdogs and safe modes, or
compiler-level hardening of the final program. This assumption is stated
here, approved by the owner on 2026-11-29; it is not an item of the list
above and is not a basis for any contract.

A contract whose every row rests only on one of these items has the basis
`trust-boundary` (approved on 2026-11-26), recorded in `premise_status.py`
(`TRUST_BOUNDARY_ITEMS` is this list; `TRUST_BOUNDARY` maps a contract to one
item). Four contracts have it, checked by `premise_status.check_trusted`:
`string_raw_parts_caller` (unit 9, item "public unsafe caller"),
`shared_raw_increment_caller` and `shared_raw_decrement_caller` (unit 6, the
same item) and `shared_non_null_caller` (unit 6, item "the compiler, `core` and
`alloc` behave as documented": a `NonNull` is not null).

## Supplementary evidence

VeriFast was adopted as an auxiliary tool (owner decision); the Kani-based
closure stays the primary method. [`docs/verification/verifast.md`](verification/verifast.md)
records a VeriFast proof, for every element type `T`, on a subset crate
assembled from the current `src/` (`tools/verifast/check.py`): every
`Capacity<T>` returned by `empty`, `try_new` or `from_validated_raw` (under
its `req`) satisfies `is_valid_layout(count * size_of::<T>(), align_of::<T>())`,
and `Capacity::layout` under that invariant has `count * size_of::<T>() <=
isize::MAX`, so its `wrapping_mul` does not wrap and the
`from_size_align_unchecked` precondition holds. This speaks to the premise of
`capacity_bytes` (the byte bound of `Capacity` for every `T`) and to the byte
bound of `layout::array`. The other contracts bound at `src/capacity.rs`
(`empty_owner`, `external_count_before_allocation`) are already `no-premise`.

It does not change any disposition in `scripts/premise_status.py` or the
certificate, and is not a basis:

- the `capacity_bytes` rows rest on the callers of
  `Capacity::from_validated_raw` (`src/deque.rs`, `src/vec/ownership.rs`),
  which are outside the subset; VeriFast proves the function under its `req`
  and does not show that those callers establish it;
- `Capacity::for_slice` is specless and not checked by VeriFast;
- the refinement checker that connects the rewritten `layout::array` to the
  product ignores unwind paths and storage liveness;
- the result is on a subset crate, connected to `src/` by sha256 pins and a
  comment-strip comparison, with a trusted overlay of std specifications and
  two `assume(false)` variance lemmas.

## Units

Each unit proves the invariants a group of contracts requires, so that its rows
close together. Counts are contracts in `premise_status.py` `STATED`.

| # | Unit | Contracts | Invariant to prove | Status |
| --- | --- | ---: | --- | --- |
| 1 | Vec and Buffer owner | 59 | `len <= cap <= limit`, `byte_valid(cap)`; reservation and range results; Drain/hole and guard states tied to the owner | First attempt reverted (it changed the product). Under the constraint: step 1 done (contracts restated, no row closed); step 2 checked (no row closed: both candidates rest on a `requires` of the enclosing function); step 3 done (scanner pins borrows and pattern bindings, 10 rows bound, none closed); step 4 done (Buffer closure harnesses verified and registered; no contract changed status); step 5 done except L11 (Vec closure harnesses for the writers without a new loop invariant; the existing loop contract of `try_resize_with_init` does not verify here); step 6 done (sized capacity paths with stubbed storage, `[(); 1]`, a failing clone with bounded counts, `Capacity::for_slice`); step 7 done (task A: the loop contract of `try_resize_with_init` restated, L11 has its closure harness; task B: the splice leaves, the whole `try_finish` with a retained tail, IntoIter and the two whole-owner replacements); step 8 done for three loops (`try_resize_owned`, `try_extend_from_within`, `try_extend_fallible`: L16, L18, L19 and the iterator-driven extenders have closure harnesses) and not for two (the empty-tail loop of `try_finish`, the loop of `Buffer::collect_rest`); step 9 done (the Buffer lends have closure harnesses for a source without a bound; `scripts/owner_closure.py` reports Buffer closed and Vec not closed, blocked by the two `Vec::from_raw_parts` calls in `src/deque.rs`; four Buffer contracts are `instantiated-kani`); step 10 below |
| 2 | Budget ledger | 15 | `occupied + available <= limit`, charge ownership | Stopped at the design (below): the ledger closure does not close. `occupied + available <= limit` holds after `commit`, cancel and `release` only for the bytes of a live entitlement. Seven product sites release a bare byte count taken from a charge retained by a storage owner of another unit, and no closure pairs an owner's layout and policy with a ledger charge. No contract moved, no file other than this document changed |
| 3 | B-tree | 53 | Node counts, cursor and parent indices, heights, node shape | Stopped at the design (below, "Unit 3: B-tree"): the premises are one invariant of a heap tree (node headers behind `NonNull`, recursive shape), which no approved basis reaches. Direction chosen by the owner on 2026-12-08 (local Kani steps, a Verus tree model, a pinned projection): first milestone done for leaf insert with split propagation; the rule text is a draft awaiting the owner. 221 rows stay stated; no contract moved |
| 4 | VecDeque | 27 | `ring(head, len, cap)`, reservation results | Steps B to E done (below): every VecDeque constructor and writer has a closure harness at `T = ()` (the retain loop under a loop contract that uses the owner-approved `cfg(kani)` getter `probe_ptr`); `owner_closure.py` closes Vec and VecDeque jointly; 8 Vec contracts moved to `instantiated-kani` (21 rows); no deque contract moves (none requires exactly the ring invariant) |
| 5 | Hash table | 19 | Table shape, credit, tag and ownership | Stopped at the design on 2026-12-08 ("Unit 5: hash table" at the end of this document). One row closed without a new rule: the literal of `RawTable::empty`, rebound to the new contract `hash_empty_owner` (`no-premise`). The table invariant is over the control bytes on the heap, not over words alone; no approved basis establishes it for every mask, and the storage pairing of a table is not the pairing of rule B. 110 rows stayed stated and six decisions were put to the owner. Owner decisions of 2026-12-08 applied since: the 7 entropy rows are `trust-boundary` under the new item for the entropy source calls, and the 2 NEON rows are `trust-boundary` under the compiler and `core` item; the 12 `Send`/`Sync` rows and the `into_iter` row are rebound to `hash_auto_trait_owner` and stay stated, with a draft rule (auto-trait shadow) awaiting confirmation. 101 rows of the unit are stated. No file under `src/` changed |
| 6 | Shared ownership | 19 | Counter words of a live owner, allocation and payload extents | Done as far as decided (section "Unit 6: Shared ownership (Rc, Arc, Weak)"): 50 rows moved without a product change. 32 rows are `pinned-credit-induction+trust` (a credit closure of the Rc handles, `scripts/credit_closure.py`, 15 Kani harnesses at `C = LocalCount`), 8 `LocalCount` bodies are on contracts without a `requires`, 10 rows are `trust-boundary` (8 `NonNull` blocks under `core-semantics`, 2 public unsafe count functions). The 14 `AtomicCount` rows stay stated (owner decision on question 3). Second step, question 2 approved: `Allocation<C, P>` is an owner (`scripts/allocation_closure.py`, 10 Kani harnesses), 1 row `instantiated-kani` and 31 `instantiated-kani+local`; 82 rows moved in all, 45 unit rows stay stated. Third step (composition of the credit and allocation closures, owner decisions `699434f`, `07fe4e4`, `cffb6b5`): 12 rows `pinned-handle-induction+trust`; then the 9 typed-transfer and Rc macro rows (owner decision of 2026-12-09, `10142d6`); 103 rows moved in all, 24 unit rows stay stated |
| 7 | Binary heap | 13 | Storage and length (on unit 1) | BinaryHeap is a wrapper of its one Vec word, closed with Vec. Under rules A and B (approved on 2026-11-28, below): 11 contracts are `instantiated-kani+local` (37 rows); `heap_restore_caller` and `heap_peek_caller` stay stated. Heap order is not a premise of any of the 13 |
| 8 | Scratch | 7 | Length at most the fixed capacity (on unit 1) | Done except `pop` (below). `Scratch` closes with six harnesses and rule D (`guarded-store`, approved 2026-11-29) for the loop store; `ScratchBuf` closes as a wrapper of Vec. Of the 18 rows, 14 are `instantiated-kani+trust` (rule C) and 2 `instantiated-kani+local`; the 2 rows of `scratch_pop_caller` stay stated (`0<len` from a guard inside `pop`). No non-proof product file changed |
| 9 | String | 6 | Byte-extent premises (on unit 1); UTF-8 invariant over every mutator | Stopped at the design, then at the first probes of rule E (approved 2026-11-29; Kani refuses a safe reference on stubbed storage, which the String methods read through; on hold). The `String::from_raw_parts` row is bound to its own contract `string_raw_parts_caller`, `trust-boundary` (1 row); the nine String model harnesses are selected by exact name (below). Earlier: String is a wrapper of one `Vec<u8>` word, and the Vec closure covers whole methods only at `T = ()`, so the String wrapper does not close under the approved bases; no contract moved, no file other than this document changed. UTF-8 is the premise of the Kani contract only and has no basis |
| 10 | Bounded Kani scenarios and the B+ ancestor read | 9 | Replace concrete-state scenarios by all-state proofs; verify `descend` against the initialized prefix | Not started |

Unit 1 comes first: it has the most rows (399) and String, BinaryHeap and
Scratch are built on `Vec`.

## Unit 1: Vec and Buffer owner

### Where the premise enters today

`len <= cap <= limit` is never derived. It enters as the `requires` of the
maintained functions (`owner_valid`), as generated `requires` on projected
callers (`scripts/callsite_projection.py`), and as `kani::assume` in three
harnesses. `Vec` holds `len: Checked<usize>`, `cap: Capacity<T>` and `limit: L`
as separate fields. The scanner lists 34 assignments to a `len` place
(`src/vec.rs` 13, `src/vec/edit.rs` 11, `src/vec/convenience.rs` 9,
`src/vec/ownership.rs` 1), two assignments to `cap` and one through the local
reference in `grow_for_push`, the three swaps of `ptr`, `len` and `cap` in
`try_reuse_larger_buffer`, and two lends of `&mut len` to
`init::collection::fill`. There is no single setter.

### Withdrawn: a closed state type with total transitions

Commits `36d250d` to `7f2e75c` moved the three words into a new type
(`Extent`) whose transitions checked their arguments and refused or clamped,
so that the invariant held for every caller. That changed the product: about
850 added and 280 removed source lines; 153, 96, 37 and 10 function bodies
that differ from `5dadd51` in the Vec, String, BinaryHeap and Scratch
benchmark executables; two more comparisons per `grow_to` call; up to 4.33%
more executed instructions (Scratch `push_pop_256`); and an unreachable error
branch in `try_push`. The change broke the constraint above and was reverted
in full on 2026-11-26 (`b7c4ab0`); the product files and the scripts that pin
their text are those of `5dadd51` again. After the revert every function body
of the four executables equals the `5dadd51` build (851, 728, 668 and 594
bodies, compared as normalized instruction lists; these builds use legacy
symbol names, which merge monomorphizations, so a comparison by name is not
usable on them). The 26 contracts it had moved to `state-invariant` are
`premise-stated-not-proved` again.

Corrections from that work that do not depend on the product change are
kept: `replaced_owner` without a `requires`, `staged_collection_loop` and the
new `safe_iterator_state` as `no-premise`, `raw_parts_owner` as the contract of
`Vec::from_raw_parts` (it had been bound to `resized_owner`), and
`c_keep_live`/`c_remove_live` returned to stated because
`VecDeque::try_retain_mut` is a second, unverified caller.

### Approach under the constraint

Design from reading the source at `27a705a`. A bullet has been run only where
it says so; the step records further down give the runs.
The full report is kept locally under `target/verification/i16/designs/`.

- **Verus cannot carry a specification on a `Vec` or `Buffer` method.** Both
  structs have a `NonNull<T>` field, which this Verus does not accept
  (`docs/direct-source-migration.md`). The word-level kernels it can see
  already have specifications; what is unproved is the glue between a kernel
  result and the field store.
- **Means: actual-Rust Kani, per instantiation, plus an inductive closure**
  (basis `instantiated-kani`). Constructors establish
  `len <= cap <= limit` and the byte bound; each of the 34 assignments of
  `len`, the swap in `try_reuse_larger_buffer`, the two lends of `&mut len` to
  `init::collection::fill` and the three writes of `cap` is run by a harness
  that assumes only the invariant and asserts it on exit. Guards (`Drain`,
  `Splice`, `ExtractIf`, `Compact`, `IntoIter`) get a pair invariant with the
  owner, established at their constructor.
- **Scanner.** `state_sites` recorded assignments and struct literals only.
  Since step 3 it also records mutable borrows of field places and struct
  pattern bindings, and a new borrow or binding of an owner word fails.
- **A premise that was false as written.** `hole_valid` required
  `len <= tail`. After `Splice::try_finish` takes the `tail_len == 0` branch
  and pushes, `len > tail_start` is reachable and `restore_tail` still runs
  (with `tail_len == 0`). Confirmed by a run and restated in step 1 (below).
- **Known not to close this way:** `try_write_vectored` exists only for `u8`,
  so it has no zero-sized instantiation; the `Vec` that `VecDeque::into_vec`
  builds from the deque's words depends on unit 4; external callers of
  `Vec::from_raw_parts` and values adopted from `std` are trust boundary.
- **Not determined without running Kani:** loop invariants on the `for`,
  `while let` and `loop` forms at `src/vec/convenience.rs`, `src/vec/edit.rs`
  and `src/boxed/buffer.rs`; stubbing of the storage functions for the sized
  capacity harnesses; solver time and memory.

### Steps

1. Restate the Drain/hole contracts to the invariant the product keeps; drop
   requirements the product checks itself.
2. Rebind the contracts whose premise is discharged inside a directly
   verified function (`admitted_cursor`, the staging and dedup ledger rows).
3. Extend the scanner to every mutation channel; bind the swap and the lends;
   add defect controls.
4. Buffer closure harnesses.
5. Vec closure harnesses without new loop invariants.
6. Second instantiations: the capacity paths at sized elements with the
   storage functions stubbed; a zero-sized array and a failing-clone type.
7. Guard pair invariants and the whole `try_finish`.
8. Loop invariants under `cfg(kani)` on four product loops, with the machine
   code comparison.
9. The closure check that maps every pinned site to a harness; only then do
   contracts move to `instantiated-kani`.
10. Split the contracts shared with VecDeque and BinaryHeap per owner.

Each step is committed and pushed. Row counts are reported from a certificate
run, not from this plan.

### Step 1: the Drain/hole contracts state the words the product keeps

Done on 2026-11-26. No product file changed and no contract changed status.

**The claim, run.** The harness
`vec::edit::panic_proofs::empty_tail_splice_publishes_past_the_tail_start`
(`src/vec/edit_proofs.rs`) runs the real `try_drain(len..len)` and
`Splice::try_finish` on a zero-sized owner for every word `len` and zero, one
or two replacement values, with no assumption on `len`. Kani 0.68 verifies
that the length ends at `tail_start + count` (or the push is refused at
`usize::MAX`) and satisfies the cover `published > tail_start`. In a
disposable copy of the source, a `kani::cover!` and an `assert!` placed in
`Drain::restore_tail` showed, on the same harness: `len > tail_start` is
reached at `restore_tail` (cover satisfied, `assert!(len <= tail_start)`
fails), and `len > tail_start` with `tail_len != 0` is not reached. The
maintained model `hole_push` had assigned `tail = next`, a write the product
does not make.

**Restated.** The words a Drain keeps are

```
tail + tail_len <= cap  &&  (len <= tail || (tail_len == 0 && len <= cap))
```

| Contract | File | Change |
| --- | --- | --- |
| `hole_valid` (spec) | `tools/memory-proof/operation-closure.verus.rs` | The invariant above, with `cap <= limit` and the byte bound as before |
| `hole_push` | same | The model-only write of `tail` is removed; `ensures` now also states `tail` unchanged |
| `hole_fill` | same | Takes the product's branch: `Splice::fill` returns `Error::Bounds` when `tail_start - len` underflows (generated from the pinned text by `scripts/closure_projection.py`). `ensures` weakened to what holds: `len` does not decrease, and stays at most `tail` when it started so |
| `drain_before_tail_restore` | `tools/memory-proof/wrapping-memory.verus.rs` | `requires` is the invariant above |
| `drain_restore_tail_caller` | `tools/memory-proof/raw-owner.verus.rs` | `requires` is the invariant above with `raw_valid` |
| `adopted_owner` | `tools/memory-proof/owner-state.verus.rs` | `byte_valid(source_cap, size)` dropped from `requires`: the function checks it as the product does (`Capacity::try_new`) |

`hole_available`, `hole_reserve`, `hole_move`, `hole_restore`, `stage_commit`,
`stage_operation`, `splice_operation`, `drain_constructor` and
`complete_splice` are unchanged in text and verify under the restated
`hole_valid`. `hole_move`, `stage_commit` and `stage_operation` still require
the phase fact `len == tail`.

The restated contracts are still `premise-stated-not-proved`: the invariant is
a `requires`, and no proof yet shows that the product establishes it at
`restore_tail`, `fill` and `move_tail` (steps 5 and 7).

Not exercised by any run: the fallback branch of
`scripts/callsite_projection.py` for other `Drain` methods carries the same
restated assumption, but every `Drain` block is routed to a maintained
function today, so that branch generates no text.

### Step 2: the two candidates stay stated

Checked on 2026-11-27. No contract changed status and no binding moved.

The plan named two rows whose premise looked discharged inside a directly
verified function.

| Row | Site | Enclosing function, direct target | Numeric `requires` of that function |
| --- | --- | --- | --- |
| `admitted_cursor` (state write) | `*state = Checked::new(wrapping_add(index, 1))`, after `while state.get() < end` | `init::driver::run`, `init-prefix` | `old(state)@ <= end` |
| `staged_collection_extent` (modular call) | `wrapping_add(len, 1)`, after `if len >= limit { return }` | `vec::staging_driver::run`, `vec-staging` | `initial_cap <= limit`, `byte_valid(initial_cap, size)` |

What was run:

- `python3 scripts/verify_direct_verus.py --target init-prefix --target
  vec-staging --mutations`: pass (290 and 287 verified, 0 errors; 8 controls
  detected, among them `init-advance`, `init-early-stop` and `staging-limit`).
  Each function has its own `verus_spec` and is verified on the product
  source.
- A one-off experiment on disposable copies (not a maintained check): with the
  numeric `requires` deleted, and again with the numeric loop invariants
  deleted too (`--multiple-errors 50`), Verus reports no error at either store.
  The failures are the loop invariant on entry, the final assertion or the
  postconditions, and the callback's precondition. The precondition of the
  `wrapping_add` at the store follows from the guard alone.

Why they stay stated. A verified function proves its body under its own
`requires`; it does not discharge that `requires`. `direct-source` is recorded
only where the callers' side is established too, and here it is not:
`init::driver::run` is called by `init::prefix::initialize` (a cursor started
at 0) and by `init::collection::fill` for `Buffer::collect`,
`Buffer::collect_rest`, `Splice::fill` and `stage_batch`, which pass an owner
length and an end; `vec::staging_driver::run` is called by
`Splice::stage_excess`. None of these callers is verified on the product
source. `scripts/premise_status.py` now records this reason for each of the two
contracts in place of the general owner reason, and
`scripts/test_verify.py` keeps them stated.

Follow-up, the two modular-call rows of those stores. The row in
`init::driver::run` had been bound to `initialized_box_prefix`, a maintained
function without a `requires` that calls `run` from 0, and so counted as
established although `run` has other callers; its twin in
`vec::staging_driver::run` counted as stated. Both are now bound to
`guarded_increment` (`tools/direct-verus/init-adapters.rs`): it has no
`requires`, takes the guard as its own branch and calls the product
`wrapping_add` below the bound, so the increment cannot wrap whatever the
caller passed. `verify_wrapping_memory.guarded_stores` pins each guard next to
its increment in the product text (`while state.get() < end`,
`if len >= limit { return }`). Basis `no-premise`; the ledger now has 26
established and 27 stated rows of 53 (25 and 28 before). The numeric
`requires` of the two functions is a different premise and stays stated under
`admitted_cursor` and `staged_collection_extent`.

Run: `scripts/verify_wrapping_memory.py --mutations` passes (388 verified,
0 errors; 9 controls detected, of which three are new: the increment without
its guard is refused by Verus with 1 error, and each moved guard fails the
source pin); `scripts/test_verify.py` 50 OK. The owner protocol was not rerun
after this change.

`c_previous_kept` was not touched: it rests on a zero-sized Kani instantiation
and belongs to `instantiated-kani`.

### Step 3: the scanner pins borrows and pattern bindings of the owner words

Done on 2026-11-27. No product file changed and no contract changed status.

**Scanner** (`tools/panic-audit/src/bin/state_sites.rs`). Two row kinds are
new, without a field-name list in the scanner:

| Kind | Recorded |
| --- | --- |
| `field_borrow` | Every `&mut` and `&raw mut` of a field place, with the chain of members (`self.drain.owner.len` gives `drain`, `owner`, `len`). The arguments of `mem::swap`, `mem::replace` and `mem::take` are such expressions |
| `field_pattern` | Every field of a struct pattern that is not a wildcard, with a flag for a `ref mut` binding. A plain binding is recorded too: against a `&mut` value, default binding modes make it a mutable reference |

On the product at this commit: 59 `field_borrow` rows and no `field_pattern`
row.

**Binding** (`scripts/caller_bindings.py`). The owner words are the storage
words of `Vec` and `Buffer`: `ptr`, `len`, `cap`, `limit`, `layout`. A row whose
place names one of them, at any position, must match the `LENDS` table by
file, function, expression and order. The check runs on the whole inventory
before any area is filtered out, so such a row in a file of another area is
refused instead of being dropped. A pattern binding of an owner word is always
refused: the product has none.

| Site | Rows | Contract (stated) |
| --- | ---: | --- |
| `Buffer::collect`, `Buffer::collect_rest`: `&mut self.len` lent to `init::collection::fill` | 2 | `buffer_span` |
| `Splice::fill`: `&mut self.drain.owner.len`; `stage_batch`: `&mut extra.len` | 2 | `splice_fill_loop` |
| `Vec::try_reuse_larger_buffer`: the operands of the three swaps | 6 | `exchanged_owners` (new) |

`exchanged_owners` (`tools/memory-proof/owner-state.verus.rs`) is a new
maintained function, verified: two valid owners exchange length and capacity,
each keeps its limit, and the product's refusals and reservation are its
branches. The body of `try_reuse_larger_buffer` is compared whole. It requires
both owners valid, so it is `premise-stated-not-proved`, and unit 1 now has 59
stated contracts (58 before). No existing contract stated the premise of the
exchange; `replaced_owner` is a whole-value replacement and does not apply,
because each owner keeps its own limit and policy.

**Pinned counts.** State writes 91, constructor fields 132 and unsafe callers
181 are unchanged. Bindings rise from 470 to 480: the ten rows above have the
new role `state-lend`, and `scripts/source_certificate.py` pins
`state_lends == 10`. The owner composition reports 565 verified and 0 errors
(564 before): `exchanged_owners` is the one added.

**Controls**, all detected. Source mutants that compile and must be refused by
the binding: an assignment to the owner length in a function without a binding
(`unbound_owner_write`), `mem::swap` and `mem::replace` on an owner word
(`unbound_owner_lend`, `unbound_owner_take`), a `ref mut` binding and a plain
binding of the length in a pattern (`owner_ref_mut_pattern`,
`owner_default_binding_pattern`), and the exchange without its limit check
(`exchange_without_limit_check`). A weakened maintained function that Verus
must reject: `exchange_without_equal_limits`. On rows
(`scripts/test_verify.py`): a borrow in a file of another area, a borrow of a
part of an owner word, a missing or reordered lend, and the scanner itself on
a sample file.

**Not finished.**

- 49 of the 59 `field_borrow` rows borrow a field that is not an owner word
  and are bound to no contract. The binding check counts them per area and
  the owner-protocol summary lists the counts (`unbound_field_borrows`):
  hash-map 11, binary-heap 9, foundation 8, btree 7, hash-set 6, deque 3,
  shared 2, string 2, bplus 1. The eight in the foundation area are the
  cursor states lent to the verified drivers (`&mut g.state` twice,
  `&mut self.state`, `&mut prefix.state`), the user's iterator and filter
  (`&mut self.replacement` twice, `&mut self.filter`) and the byte buffer of
  `CharBytes`. A new borrow of such a field does not fail any check.
- The other areas (String, B-tree, hash, BinaryHeap, VecDeque, Scratch) do not
  read `state_sites` rows at all: their scripts bind unsafe blocks from the
  `unsafe_sites` scanner, and `caller_bindings.py` has always filtered their
  assignments and constructor fields out. Only the owner-word guard above
  covers their files. Their own writes are not bound by this step.
- Channels the scanner does not record: a method call that borrows its field
  receiver by auto-reference (the methods called on `len`, `cap` and `limit`
  places today are `get`, `layout`, `max_len`, `saturating_sub` and `min`,
  found by a text search and not pinned), the operand of `addr_of_mut!`
  (an unparsed macro body; every use today is inside an unsafe block), and a
  borrow of an element or of a dereference of a field (`&mut self.x[i]`,
  `&mut *self.x`).

### Step 4: Buffer closure harnesses

Done on 2026-11-27. No product file changed and no contract changed status:
`scripts/premise_status.py` is untouched and the basis `instantiated-kani` is
still not implemented. This step adds verified harnesses and registers them.

Before the step, `python3 scripts/verify_owner_protocol.py --mutations` was run
on `bc757eb` (the run that step 2 left open): pass, 1,246 s, 65 results,
`source_closure_complete`, no reused prerequisite.

**Fixture** (`src/boxed/buffer_proofs.rs`). `closure_invariant` is the Buffer
invariant in the owner's own words:
`len <= cap && layout::array::<T>(cap) == Ok(layout)`. The second part is the
byte bound `cap * size <= isize::MAX` and the stored layout; for a zero-sized
element every capacity has the same zero-byte layout, so it constrains nothing
but the layout word. `closure_owner::<T>()` builds an owner from arbitrary
length and capacity words, assumes `closure_invariant` and nothing else, and is
the only place where a closure harness assumes anything about the owner. Each
harness asserts `closure_invariant` on every return.

| Harness (`boxed::buffer::proofs::`) | Method | Element | Inputs besides the owner |
| --- | --- | --- | --- |
| `closure_new_establishes_the_invariant` | `new` | `()`, `u8`, `u64`, `[u64; 200]`, a 64-aligned 64-byte type | none |
| `closure_reserve_preserves_the_invariant_for_every_unit_owner` | `reserve` | `()` | every `additional` and `hint` |
| `closure_push_preserves_the_invariant_for_every_unit_owner` | `push` (and `reserve`) | `()` | every `hint` |
| `closure_append_preserves_the_invariant_for_every_unit_owner` | `append` (and `reserve`) | `()` | a slice of every length |
| `closure_collect_preserves_the_invariant_for_every_unit_owner_and_two_value_source` | `collect`, `collect_rest` | `()` | a source that yields at most two values; every call may fail, every size hint is an arbitrary word or an error |
| `closure_finish_transfers_exactly_the_length_of_every_unit_owner` | `finish` | `()` | none |
| `sized::closure_reserve_preserves_the_invariant_for_every_sized_owner` | `reserve` | `u8`, `u64`, `[u64; 200]`, the aligned type | every `additional` and `hint`; `storage::reallocate` stubbed |
| `sized::closure_finish_transfers_exactly_the_length_of_every_sized_owner` | `finish` | the same four | `storage::reallocate` and `storage::deallocate` stubbed |

`finish` consumes the owner, so its harnesses assert the words of the returned
Box (length equal to the owner's length, same address) instead of the invariant.

**Stubbing works here.** `-Z stubbing` replaces `storage::reallocate` (an
`#[inline(always)] unsafe fn`) and `storage::deallocate` in this crate: Kani
0.68 lists both stubs for the harness and verifies it. The stub of `reallocate`
returns the same pointer or `Error::Allocation`, chosen freshly, and touches no
byte, so the capacity word of a sized owner ranges over every count with a
valid array layout. The cover statements of the sized reserve harness are
satisfied for each of the four types: a grown capacity, an allocator refusal
and a layout refusal. A harness with a stub attribute does not compile in a
Kani run without `-Z stubbing` (`error: Using the stub attribute requires
activating the unstable stubbing feature`), and `scripts/verify.py` selects
`boxed::buffer::proofs::` by prefix without that option, so the two sized
harnesses are in a module under `cfg(jzap_closure_stubs)`. That name is not in
the manifest's `check-cfg` list (the manifest was not edited): every Kani build
now prints one `unexpected cfg` warning for it.

**`collect_rest` without a loop invariant.** The source of the collect harness
yields at most two values, so the cursor loop of `init::collection::fill` and
the `loop` of `collect_rest` are unwound (`kani::unwind(5)`) and no product loop
needs an invariant. The length and capacity words are arbitrary; the bound is
on the number of values only. The covers show a run that takes two values and
returns `Ok`, a storage error and a source error. An unbounded source was not
run: with `--cfg jzap_init_loop_contracts` the fill loop would be abstracted,
but the `loop` of `collect_rest` has no invariant and a source that never ends
does not unwind.

**Registration** (`scripts/verify_source.py`). `CLOSURE` appends the six
unit-element harnesses to the `buffer` group (10 harnesses in its Kani
invocation, 4 before). `EXTRA` is new: a second Kani invocation of the same
group for harnesses that need options the group does not use, here
`-Z stubbing` and `--cfg jzap_closure_stubs` for the two sized harnesses. A
control takes the options of the invocation that owns its harness. Nine
controls are new; each mutates `src/boxed/buffer.rs` in a disposable copy so
that one writer breaks the invariant, and must end in a solver counterexample:

| Control | Mutation | Harness that must fail |
| --- | --- | --- |
| `closure-buffer-new-length` | `new` starts with length 1 | `closure_new_...` |
| `closure-buffer-reserve-capacity` | `reserve` publishes `additional` as the capacity | `closure_reserve_..._unit_owner` |
| `closure-buffer-push-length` | `push` publishes `needed + 1` | `closure_push_...` |
| `closure-buffer-append-length` | `append` publishes `needed + 1` | `closure_append_...` |
| `closure-buffer-collect-initial-bound` | the first span ends one past the reserved end | `closure_collect_...` |
| `closure-buffer-collect-growth-bound` | the later spans end one past the capacity | `closure_collect_...` |
| `closure-buffer-finish-length` | `finish` hands over `cap` elements | `closure_finish_..._unit_owner` |
| `closure-buffer-sized-reserve-layout` | `reserve` stores the layout of `needed`, not of the new capacity | `sized::closure_reserve_...` |
| `closure-buffer-sized-finish-length` | as `closure-buffer-finish-length` | `sized::closure_finish_...` |

**Run.** `python3 scripts/verify_source.py --group buffer --mutations`: pass in
397 s. Direct Verus target `buffer` with its mutations; Kani 0.68.0 (CBMC
6.11.0, CaDiCaL, `--object-bits 10`): 10 of 10 and 2 of 2 harnesses verified;
16 of 16 controls detected (7 existing, 9 new). Solver times: the collect
harness 42 s, the sized reserve harness 17 s, the sized finish harness 5 s,
every other new harness under 2 s. Peak memory was not measured.
`python3 scripts/test_verify.py`: 50 OK. No pinned count changed.

**Not covered.**

- `Buffer::drop` writes no word and was not given a harness; its
  `needs_drop` branch cannot run for an arbitrary length.
- `push`, `append` and `collect` at a sized element: they write through the
  pointer, so a harness would need storage of arbitrary size.
- A source that yields more than two values (above).
- The harnesses use `Unmetered`. A metered policy changes only what
  `storage::reallocate` does with the budget, which the unit-element paths
  (equal sizes return early) and the stub do not execute.
- The closure check that maps every pinned Buffer site to these harnesses and
  the status change of `buffer_reserve`, `buffer_push`, `buffer_finish`,
  `buffer_collect`, `buffer_span` and `reservation_before_bulk_write` are
  step 9.

### Step 5: Vec closure harnesses without new loop invariants

Done on 2026-11-27. No product file changed and no contract changed status.

**Site list, checked against the source at `bc757eb`** (a text search for
assignments, swaps and `&mut` of the owner words in `src/vec.rs` and
`src/vec/*.rs`): 34 assignments to a `len` place (`vec.rs` 13,
`convenience.rs` 9, `edit.rs` 11, `ownership.rs` 1), the swap at `vec.rs:490`,
the two lends at `edit.rs:450` and `edit.rs:678`, and three capacity writes
(`vec.rs:327`; `vec.rs:811` through the reference, stored at `vec.rs:359`; the
swap at `vec.rs:491`). The design report's list is complete for these
channels; no further writer was found. `limit` is never assigned. Two
whole-owner replacements exist and have no harness of their own
(`mem::swap(self, &mut replacement)` at `vec.rs:700` in `try_clone_from` and at
`ownership.rs:252` in `IntoIter::try_clone_from`): each side is a complete
owner built by other methods.

**Fixture** (`src/vec/query_proofs.rs`). `closure_invariant` is
`len <= cap <= limit` read from the owner's words. `closure_owner::<T, P, L>`
builds an owner of zero-sized elements from arbitrary length and capacity
words under a given policy and limit, assumes `closure_invariant` and nothing
else, and is the only place where a closure harness assumes anything about an
owner. `closure_exit` asserts the invariant and the unchanged limit. Every
harness runs under `LengthLimit` with an arbitrary limit and under
`Unlimited`, unless the method exists for one policy only.

A guard built directly, not by its constructor, assumes only its pair
invariant with a `closure_owner` (`src/vec/edit_proofs.rs`):
`closure_drain` assumes `closure_drain_invariant`,
`tail_start + tail_len <= cap && (len <= tail_start || tail_len == 0)`, over
any ordered `Span`; the `ExtractIf` drop harness assumes
`closure_extract_invariant`, a valid `Extraction` whose total is at most the
capacity. The constructor harnesses assert these pair invariants instead of
assuming them.

| Site | Function | Harness | Result |
| --- | --- | --- | --- |
| `vec.rs:98` | `new` | `metadata_proofs::closure_empty_constructors_establish_the_invariant` (`()`, `[(); 3]`, `u8`, `u64`, `[u64; 200]`, a 64-aligned type) | verified |
| `vec.rs:189` | `empty`, `new_in`, `with_limit`, `with_limit_in` | the same harness | verified |
| | `try_with_capacity(_in)`, `try_with_capacity_and_limit(_in)` | `metadata_proofs::closure_capacity_constructors_establish_the_invariant` (`()`) | verified |
| | `try_from_slice_in` | `metadata_proofs::closure_slice_constructor_establishes_the_invariant` (`()`, every slice length) | verified |
| `ownership.rs:87`, `:122` | `try_from_std_in`, `from_boxed_slice` | `metadata_proofs::closure_adopting_constructors_establish_the_invariant_for_unit_storage` (`()` only; the `std` facts of a sized value are trust boundary) | verified |
| L1 `vec.rs:381` | `try_insert` | `metadata_proofs::closure_insert_preserves_the_invariant` | verified |
| L2 `vec.rs:386` | `pop` | `metadata_proofs::closure_pop_preserves_the_invariant` | verified |
| L3 `vec.rs:397` | `remove` | `metadata_proofs::closure_remove_preserves_the_invariant` | verified |
| L4 `vec.rs:403` | `swap_remove` | `metadata_proofs::closure_swap_remove_preserves_the_invariant` | verified |
| L5 `vec.rs:417` | `truncate` | `metadata_proofs::closure_truncate_preserves_the_invariant` | verified |
| L6 `vec.rs:446` | `try_extend_copy` | `metadata_proofs::closure_extend_copy_preserves_the_invariant` | verified |
| L7, L8 `vec.rs:462-463` | `try_append` | `metadata_proofs::closure_append_preserves_the_invariant_of_both_owners` (all four pairs of length policies) | verified |
| S1, C3 `vec.rs:489-491` | `try_reuse_larger_buffer` | `metadata_proofs::closure_buffer_exchange_preserves_the_invariant_of_both_owners` (two arbitrary limits) and `..._of_both_unlimited_owners`; both owners charge one `Budget::Limited` | verified |
| L9, L10 `vec.rs:507-508` | `try_split_off` | `metadata_proofs::closure_split_off_preserves_the_invariant_of_both_owners` | verified |
| L11 `vec.rs:541` | `try_resize_with_init` | none | **not verified**, see below |
| L13 `vec.rs:686` | `try_clone` | `metadata_proofs::closure_clone_establishes_the_invariant_of_the_copy` (`()`: the bulk hook, so the copy is published by L6) | verified |
| L14 `convenience.rs:32` | `push_within_capacity` | `metadata_proofs::closure_push_within_capacity_preserves_the_invariant` | verified |
| L15 `convenience.rs:89` | `try_set_len` | `metadata_proofs::closure_set_len_preserves_the_invariant` | verified |
| L17 `convenience.rs:153` | `try_extend_copy_from_within` | `metadata_proofs::closure_extend_copy_from_within_preserves_the_invariant` (both endpoints of any `Bound` form) | verified |
| L20 `convenience.rs:246` | `try_into_array` | `metadata_proofs::closure_into_array_preserves_the_invariant_of_a_returned_owner` (`N` = 0, 1, 3, `usize::MAX`) | verified; the store of 0 is followed only by the owner's drop, so the harness cannot observe it |
| L21 `convenience.rs:267` | `try_from_array_in` | `metadata_proofs::closure_array_constructor_establishes_the_invariant` (`N` = 0, 1, 3, `usize::MAX`) | verified |
| `convenience.rs:371` | `try_into_flattened` (through `from_raw_parts`) | `metadata_proofs::closure_flatten_establishes_the_invariant_of_the_element_owner` (`[(); N]`, `N` = 0, 1, 3, `usize::MAX`) | verified |
| L23 `edit.rs:53` | `Compact::drop` | the callback-error return of the two harnesses below | verified through them; no stand-alone harness, see below |
| L24 `edit.rs:93` | `try_retain_mut` | `edit::panic_proofs::closure_retain_preserves_the_invariant` | verified |
| L25 `edit.rs:149` | `try_dedup_by` | `edit::panic_proofs::closure_dedup_preserves_the_invariant` | verified |
| L26 `edit.rs:184` | `try_drain` | `edit::panic_proofs::closure_drain_constructor_establishes_the_pair_invariant` | verified |
| L27 `edit.rs:203` | `try_extract_if` | `edit::panic_proofs::closure_extract_constructor_establishes_the_pair_invariant` | verified |
| L28 `edit.rs:280` | `Drain::restore_tail` | `edit::panic_proofs::closure_drain_drop_restores_the_invariant_from_every_pair_state` (after one `next` and one `next_back`) | verified |
| L29 `edit.rs:406` | `ExtractIf::drop` | `edit::panic_proofs::closure_extract_drop_restores_the_invariant_from_every_pair_state` | verified |
| F1 `edit.rs:450` | `Splice::fill` | `edit::panic_proofs::closure_splice_fill_preserves_the_owner_and_pair_invariants` (a source without a bound; the cursor loop under its existing contract) | verified |
| L33 `edit.rs:695` | `stage_push` | `edit::panic_proofs::closure_stage_push_preserves_the_invariant` | verified |
| F2 `edit.rs:678` | `stage_batch` | `edit::panic_proofs::closure_stage_batch_preserves_the_invariant` (a source without a bound) | verified |
| L34 `ownership.rs:155` | `into_iter` | `ownership::panic_proofs::closure_into_iter_preserves_the_invariant` | verified |
| C1 `vec.rs:327` | `resize_storage` | `growth_proofs::closure_reserve_...`, `closure_reserve_exact_...`, `closure_grow_...`, `closure_reserve_length_preserves_the_invariant` | verified |
| C2 `vec.rs:811`, `:359` | `grow_for_push`, `try_push` | `growth_proofs::closure_push_preserves_the_invariant` | verified |
| C1 | `try_shrink_to`, `try_shrink_to_fit` | `growth_proofs::closure_shrink_preserves_the_invariant_of_a_unit_owner` | verified, but a zero-sized element returns before the write; the sized run is step 6 |

All of these are at zero-sized elements with `Unmetered` (the exchange with
one `Budget::Limited`). The harnesses assume nothing but the fixture; the two
drop harnesses of a directly built guard assume its pair invariant.

**L11 is not verified: the loop contract of `try_resize_with_init` does not
verify in this environment.** A closure harness for it (the fixture, a callback
that fails, skips the write or writes, both limit policies) fails under
`-Z loop-contracts`, and so does the existing harness
`panic_proofs::vec_resize_covers_every_length_and_callback_result`, run as
`scripts/verify_panic_paths.py` runs it (`RUSTFLAGS="--cfg
jzap_loop_contracts" cargo kani --lib -Z loop-contracts --exact --harness ...`,
Z3 on `PATH`): `VERIFICATION:- FAILED` with the failed checks
`__CPROVER_contracts_car_set_insert` "ptr NULL or writable up to size" and two
"dereference failure: pointer outside object bounds". The result is the same on
unmodified `bc757eb`, on the initial snapshot `59f729b`, with CaDiCaL, and with
`--object-bits 10`; Kani 0.68.0, CBMC 6.11.0. The failing checks belong to the
write-set instrumentation of the loop contract, not to an assertion of the
harness, and the cause was not isolated. The closure harness additionally fails
its exit assertions; with the instrumentation failing, that is not evidence
about the product. The harness was not committed. `verify_panic_paths.py` was
not run in this step; its entry for this harness is expected to report
"unproved" here. No record of this failure was found in `docs/`.

**L23 has no stand-alone harness.** `Compaction` has no constructor for an
arbitrary valid state outside its module (`Extraction` has
`from_cursor_state` under `cfg(kani)`; `Compaction` does not, and adding one
edits a product file). `Compact::drop` runs on the callback-error return of the
retain and dedup harnesses, from the states the driver's loop contracts admit;
the control `closure-vec-compact-drop-length` shows that this return reaches
the store.

**Registration and controls** (`scripts/verify_source.py`). 37 harnesses in
five groups; 41 controls, at least one per harness. Each control changes one
product place in a disposable copy and must end in a solver counterexample of
the named harness. Most make the writer publish a word that breaks the
invariant; the others drop a call or change a guard so that another asserted
result fails (`closure-vec-slice-extension`,
`closure-vec-into-array-length-check`, `closure-vec-reserve-length-growth`,
`closure-vec-shrink-unit-return`).

| Group | Harnesses before, after | Controls before, after | Run time | Result |
| --- | --- | --- | ---: | --- |
| `owner-metadata` | 4, 26 | 4, 29 | 764 s | pass |
| `vec-layout-growth` | 4, 10 | 5, 11 | 224 s | pass |
| `vec-compaction` (Z3) | 2, 4 | 0, 3 | 274 s | pass |
| `vec-splice-fill` (`jzap_init_loop_contracts`) | 4, 9 | 4, 9 | 368 s | pass |
| `vec-extraction` | 1, 3 | 0, 2 | 82 s | pass |

Each line is `python3 scripts/verify_source.py --group <name> --mutations`
(the group's direct Verus targets with their mutations, then Kani 0.68.0 with
CBMC 6.11.0, `--object-bits 10`). Every harness verified and every control was
detected. Solver times of the new harnesses: retain and dedup 17 s and 18 s,
flatten 10 s, splice fill 8 s, every other one at most 5.3 s. Peak memory was
not measured. `python3 scripts/test_verify.py`: 50 OK.

The drain, staging and extraction harnesses are in
`src/vec/edit_proofs.rs`, which compiles only with `--cfg
jzap_loop_contracts`. `stage_push` and `stage_batch` are registered in
`vec-splice-fill`, not in `vec-staging`: that group runs without loop
contracts, and `stage_batch` runs the shared cursor loop under its contract.
The groups `vec-staging` (3 harnesses, pinned by
`verify_owner_protocol.py`) and `vec-cursors` (4, pinned by
`verify_wrapping_memory.py`) are unchanged, and no pinned count changed.

**Not covered by this step.**

| Site | Reason |
| --- | --- |
| L11 `vec.rs:541` `try_resize_with_init`, and with it `try_resize`, `try_resize_with`, the per-element branch of `try_extend_cloned` and `try_clone_in` | the existing loop contract does not verify here (above) |
| L12 `vec.rs:589` `try_extend_cloned`, witness branch | `()` takes the bulk hook; step 6 |
| L16 `convenience.rs:129` `try_extend_from_within` | needs a new invariant on a `for` loop; step 8 |
| L18, L19 `convenience.rs:213`, `:233` `try_resize_owned` | needs a new invariant on a `while` loop; step 8 |
| L22 `convenience.rs:424` `try_write_vectored` | exists for `u8` only; no zero-sized instantiation |
| L30 `edit.rs:518`, L31, L32 `edit.rs:592-593` `Splice::try_finish`, `stage_excess` | step 7; the `tail_len == 0` branch needs a loop invariant (step 8) |
| `try_extend_fallible`, `try_extend`, `try_from_iter_in`, `try_from_fallible_iter_in` | no direct write; their `while let` loop over `try_push` has no invariant |
| `try_clone_from` (`vec.rs:700`), `IntoIter::try_clone_from` (`ownership.rs:252`) | whole-owner replacement, no harness |
| `try_write_fmt` and the `SuffixGuard` sites other than through `truncate` | `u8` only; not run |
| `deque.rs:522`, `deque.rs:579`, `string/convert.rs:218` (`Vec::from_raw_parts`) | other units and the public unsafe boundary |
| every sized element, every metered policy other than the one exchange fixture, every `needs_drop` path | step 6 for the capacity paths; the rest is not runnable for all words |

The closure check that maps each pinned site to its harness, and any status
change, are step 9.

### Step 6: second instantiations

Done on 2026-11-27. No product file changed and no contract changed status.

**(a) The capacity paths at sized elements, with the storage functions
stubbed** (`src/vec/growth_proofs.rs`, module `sized`). `-Z stubbing` replaces
`storage::allocate`, `storage::reallocate` and `storage::deallocate` in this
crate; Kani lists the three stubs for each harness. `allocate` returns an
aligned address or `Error::Allocation`, `reallocate` returns the same pointer
or `Error::Allocation`, each chosen freshly on every call, and `deallocate`
does nothing, so no storage exists and the words range over every admitted
value. The fixture `closure_sized_owner::<T, L>` takes any length and any
capacity that `Capacity::try_new` admits and assumes `closure_invariant` and
nothing else; the admission is the byte bound of the closed `Capacity` type.
Every harness asserts `closure_invariant`, the unchanged limit and the byte
bound (`layout::array::<T>(cap)` is `Ok`) on every return, for `u8`, `u64`,
`[u64; 200]` (1,600 bytes) and a 64-aligned 64-byte type, under `LengthLimit`
with an arbitrary limit and under `Unlimited`.

| Harness (`vec::growth_proofs::sized::`) | Entry point | Solver time |
| --- | --- | ---: |
| `closure_reserve_preserves_the_invariant_of_every_sized_owner` | `try_reserve` | 66 s |
| `closure_reserve_exact_preserves_the_invariant_of_every_sized_owner` | `try_reserve_exact` | 55 s |
| `closure_grow_preserves_the_invariant_of_every_sized_owner` | `grow`, both `exact` values | 24 s |
| `closure_reserve_length_preserves_the_invariant_of_every_sized_owner` | `reserve_length` | 23 s |
| `closure_shrink_preserves_the_invariant_of_every_sized_owner` | `try_shrink_to`, `try_shrink_to_fit` | 44 s |
| `closure_push_growth_preserves_the_invariant_of_every_sized_owner` | `grow_for_push`, called as `try_push` calls it when `len >= cap` | 19 s |
| `closure_capacity_constructors_establish_the_invariant_of_every_sized_owner` | `try_with_capacity_in`, `try_with_capacity_and_limit_in` | 15 s |

The covers are satisfied for each type and policy: a grown capacity, an
allocator refusal and a layout refusal of the two reserve harnesses; a shrunk
capacity and a refusal of the shrink harness. Limits of this instantiation:
the stubs do not run the budget steps of the storage functions; the stub of
`reallocate` refuses with `Error::Allocation` only (the alignment refusal of
the real function is not modelled; `Vec` never changes the alignment);
`try_push` itself is not run, because its element write needs storage: the
harness calls `grow_for_push` on the owner's words and makes the two stores
of `vec.rs:358-359` itself.

**(b) `T = [(); 1]`, the bitwise branch of `try_extend_cloned` (L12,
`vec.rs:589`).** `[(); 1]` has a copy witness and no bulk hook.
`metadata_proofs::closure_extend_cloned_witness_preserves_the_invariant`
asserts the witness, runs the method from a `closure_owner` on a slice of every
length and asserts the invariant. The control `closure-vec-witness-length`
mutates the store of that branch and is detected, so the branch is the one
that ran.

**(c) A zero-sized type whose clone fails or succeeds on every call**
(`ClosureFlaky`: no witness, no hook). These harnesses carry an assumption
beyond the shared invariant and are **not closure evidence**: every call asks
for at most two new elements (`CLOSURE_CLONES`), so that the element loops are
unwound. They run without `--cfg jzap_loop_contracts`, so the loop of
`try_resize_with_init`, whose contract does not verify here (step 5), is
unwound as well. The owner is a `closure_owner`: its length, capacity and
limit are arbitrary.

| Harness (`vec::metadata_proofs::`) | Method | Stores reached | Extra assumption |
| --- | --- | --- | --- |
| `closure_bounded_extend_cloned_returns_preserve_the_invariant` | `try_extend_cloned` (per-element branch) | L11 | the source has at most 2 elements |
| `closure_bounded_resize_returns_preserve_the_invariant` | `try_resize` | L5, L11 | `new_len <= len + 2` |
| `closure_bounded_resize_owned_returns_preserve_the_invariant` | `try_resize_owned` | L5, L18, L19 | `new_len <= len + 2` |
| `closure_bounded_extend_from_within_returns_preserve_the_invariant` | `try_extend_from_within` | L16 | the range has at most 2 elements |

Each asserts the invariant and the exact length on the success return and on
the error return (the `SuffixGuard` restores the length); the covers show a
success with two new elements and a clone failure. L11, L16, L18 and L19 stay
without closure evidence: the bounded runs do not replace the all-count
harnesses of step 8.

**(d) `Capacity::for_slice`** (`src/layout/proofs.rs`; the proof module of
`capacity.rs` is inside the product file).
`layout::proofs::closure_slice_capacity_matches_the_slice_layout`: for `()`
and `[(); 3]`, a slice of every length and every limit gives the limit as the
count and a zero-byte layout; for `u8`, `u64` and `[u64; 200]`, each prefix of
a real three-element array gives its length and the layout of that slice. A
longer sized slice needs storage: that a valid slice satisfies the byte bound
is the trust boundary on `core`, not shown here.

**Registration** (`scripts/verify_source.py`). The seven stubbed harnesses are
an `EXTRA` invocation of `vec-layout-growth` (`-Z stubbing`,
`--cfg jzap_closure_stubs`). The witness harness is appended to `clone` and
the slice-capacity harness to `layout`. The four bounded harnesses are an
`EXTRA` invocation of `clone` without loop contracts, marked
`extra_assumption`. Fourteen controls are new, one per harness and two for
`try_resize_owned`.

**Run**, all on the tree of this step, each
`python3 scripts/verify_source.py --group <name> --mutations`:

| Group | Harnesses (main, extra) | Controls | Run time | Result |
| --- | --- | ---: | ---: | --- |
| `vec-layout-growth` | 10, 7 stubbed | 18 (11 before) | 756 s | pass |
| `clone` | 3 (2 before), 4 bounded | 7 (1 before) | 480 s | pass |
| `layout` | 3 (2 before) | 4 (3 before) | 75 s | pass |
| `owner-metadata` (rerun, its proof file changed) | 26 | 29 | 763 s | pass |
| `vec-compaction` (rerun) | 4 | 3 | 250 s | pass |
| `vec-splice-fill` (rerun) | 9 | 9 | 376 s | pass |
| `vec-extraction` (rerun) | 3 | 2 | 80 s | pass |
| `buffer` (rerun) | 10, 2 stubbed | 16 | 388 s | pass |

Every harness verified and every control was detected. Solver times of the
new harnesses besides the table above: the four bounded harnesses 11 s to
23 s, the witness harness 3 s, the slice-capacity harness 1 s. Peak memory
was not measured. `python3 scripts/test_verify.py`: 50 OK.
`python3 scripts/verify_owner_protocol.py --mutations` on the same tree: pass,
1,288 s, 65 results, 26 actual-Rust harnesses and 3 staging harnesses as in
the run before step 4. No pinned count changed in any script: the groups
`vec-staging` and `vec-cursors` were not extended.
`cargo kani --lib --harness boxed::buffer::proofs::`, the prefix selection of
`scripts/verify.py` for the Box area, verifies 7 of 7 (1 before step 4).
Not run: `scripts/verify_panic_paths.py`, `scripts/source_certificate.py`,
`scripts/verify.py`.

**Sites after steps 4 to 6.**

| Evidence | Sites |
| --- | --- |
| Closure harness at a zero-sized element (only the shared invariant, or the guard's pair invariant, assumed) | the constructors `new`, `empty` and their `*_in` forms, `try_from_array_in` (L21), `try_into_flattened`; L1-L10, L12 (at `[(); 1]`), L13-L15, L17, L20, L23 (through retain and dedup), L24-L29, L33, L34; S1/C3; F1, F2; C1, C2; Buffer `new`, `reserve`, `push`, `append`, `finish` |
| The same, and at four sized elements with the storage functions stubbed | C1 and C2 through `try_reserve`, `try_reserve_exact`, `grow`, `reserve_length`, `try_shrink_to`, `grow_for_push`; the capacity constructors; Buffer `reserve` and `finish` |
| Harness with an extra assumption (a bound on the request), not closure evidence | L11, L16, L18, L19 (at most two new elements); Buffer `collect` and `collect_rest` (a source of at most two values) |
| No harness | L22, L30, L31, L32; the iterator-driven extenders; the two whole-owner replacements; `try_write_fmt`; the `Vec::from_raw_parts` calls outside `src/vec` |

### Step 7, task A: the loop contract of `try_resize_with_init`

Done on 2026-11-27. One product line changed, inside a `cfg(kani)` attribute;
no contract changed status.

**The failure, isolated.** Kani gives CBMC no write set for a loop, so CBMC
infers one. For every place the loop writes through a pointer (`(*p).len`,
and in the callees it inlines for this analysis `(*q).initialized` of the
`InitSlot`), it takes every local pointer its alias analysis puts in the same
class, casts it to the pointer type of that write and adds the field at that
offset. The analysis does not look at types. The closure that Kani builds from
the loop invariant borrows each place the invariant names, and those borrows
are local pointers of that class. The write set is taken once, at loop entry.

With the invariant as it was (`guard.owner.len.get()`,
`guard.original == original`, `guard.owner.ptr == on_entry(..)`,
`guard.owner.cap.get() == on_entry(..)`), the instrumented program of
`panic_proofs::vec_resize_covers_every_length_and_callback_result` lists 26
targets (`goto-instrument --show-goto-functions` on the kept program). A trace
of the failing check (`cbmc --trace --property
__CPROVER_contracts_car_set_insert.assertion.1`) gives:

| Target (index) | From the borrow | Address at loop entry | Effect |
| --- | --- | --- | --- |
| `(*guard.owner).len` (0 to 4) | the owner pointer | `&v.len`, 8 bytes | the write the loop makes |
| `((InitSlot*)p).initialized`, `((Vec*)p).len` (5, 6) | `p = &v.len` | `&v.cap`, 1 and 8 bytes | the loop may change `cap`; the invariant restated it with `on_entry` |
| the same two (11, 12) | `p = &v.cap` | `&v.limit`, 1 and 8 bytes | the loop may change `limit`; nothing restated it |
| `((InitSlot*)p).initialized` (18) | `p = &guard.original` | `&guard + 16`, one byte past the 16-byte guard | `car_set_insert` asserts that a target is writable: **"ptr NULL or writable up to size" fails**; the two "pointer outside object bounds" failures are reads of this target and of index 19 |

So the instrumentation failure came from `guard.original == original` in the
invariant, and the unframed `limit` came from `guard.owner.cap.get()`. Neither
is a defect of the product loop.

**Minimal reproduction** (a disposable crate outside the repository; kept
locally under `target/verification/i16/step7/repro/`): an owner of four words,
a guard holding `&mut Owner` and a word, a slot with a flag, the same loop.
Kani 0.68.0, CBMC 6.11.0, Z3 4.16.0, one run per variant of the invariant:

| Variant | Result |
| --- | --- |
| the product's form | the same three failed checks, and the harness's frame assertion on `cap` and `limit` |
| without `guard.original` | `car_set_insert` still fails, at the target built from the `on_entry` copy of the pointer word: that copy is a pointer of the class, and offset 8 from the one-byte object it points to is outside it (trace) |
| the length only, by field | no instrumentation failure; the frame assertion fails (the word after `len` is in the write set) |
| the product's form with `kani::loop_modifies(&guard.owner.len)` | "Check that var_N is assignable" fails for the compiler temporaries of the loop body and for `slot`: an explicit write set has to name every local the body assigns, and temporaries have no name |
| the length only, read through a `&self` getter of the owner | no instrumentation failure. The targets built from the invariant's borrow are `(*owner).len` and the byte at offset 8 of the owner. The model's body also gives whole-object targets (the owner and its storage, through pointers the body loads inside the loop), so the model's frame assertion still fails; the product's write set has no such target (below) |

**The fix** (`src/vec.rs:531`, the whole edit):

```
#[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(original <= guard.owner.len() && guard.owner.len() <= new_len))]
```

`guard.owner.len()` borrows the owner whole, so the only pointer of the class
is the owner's address. The reproduction shows the mechanism, not the fix: the
fix is checked on the product. The write set of the same harness is then 10
entries, all of them listed by `goto-instrument`:
`(*guard.owner).len` (twice), the byte at offset 8 of the owner (twice; it is
the low byte of `len`, the trace above has `&v.len` at offset 8) and six
locals of the body. `ptr`, `cap`, `limit` and the guard are outside it and
need no clause. This depends on the layout of `Vec<(), Unmetered, L>` and of
`InitSlot<()>` under this toolchain; if byte 8 were another word, the closure
harness below would fail, not pass.

**Pins changed.**

| Pin | Change |
| --- | --- |
| `scripts/callsite_projection.py`, `RESIZE_WITH_INIT` | the attribute text inside the pinned function body |
| `tools/panic-audit/src/main.rs`, the loop-predicate grammar | `.get()` on `guard.owner.len` and `guard.owner.cap` is no longer accepted, and `src/vec.rs::try_resize_with_init` left the list of loops with metadata getters. The new predicate is accepted as this exact text at this loop only (`OWNER_LENGTH_INVARIANTS`), and only when `Vec::len` is the reviewed one-expression getter (`reviewed_owner_length`). Two unit tests are new (the predicate at another file, function or with a changed text is refused; a changed getter is refused), one is extended |

**Harnesses.**

| Harness | Assumes | Result | Solver time |
| --- | --- | --- | ---: |
| `panic_proofs::vec_resize_covers_every_length_and_callback_result` (existing; `RUSTFLAGS="--cfg jzap_loop_contracts" cargo kani --lib -Z loop-contracts --exact --harness ..`, Z3 on `PATH`) | `len <= limit` on a `cap == limit` owner | verified | 11 s |
| `vec::metadata_proofs::closure_resize_with_init_preserves_the_invariant` (new; L11) | `closure_owner` only | verified, in the `owner-metadata` group (CaDiCaL) | 25 s |

The closure harness runs the method on every length and capacity word under
`LengthLimit` with any limit and under `Unlimited`, for every requested
length; the callback fails, returns without a write or writes, chosen on every
call. It asserts the invariant, the unchanged limit and pointer, a capacity
that did not shrink and the exact length on every return (the error returns
go through the `SuffixGuard`). Covers satisfied: growth, a callback error, a
missing write, and a limit refusal (limited case). Two controls are new and
detected: `closure-vec-resize-init-length` (the store publishes
`usize::MAX`) and `closure-vec-resize-init-reservation` (the reservation asks
for nothing).

**Run.**

- `python3 scripts/verify_source.py --group owner-metadata --mutations`: pass
  in 1,050 s; 27 of 27 harnesses verified, 31 of 31 controls detected.
- Machine code. The four benchmark executables built from an export of
  `4e0158a` and from an export of this tree, in two directories of equal path
  length: 851, 728, 668 and 594 function bodies, all identical (only first 0,
  only second 0, each). Built one after the other in the same directory, the
  four files are byte-identical.
- `cargo fmt --check`: clean. `cargo test --locked --offline --features std`:
  460 passed, 0 failed. `cargo clippy --locked --offline --lib` with
  `--all-features` and with `--no-default-features`, `-D warnings`: clean.
- `cargo test` of `tools/panic-audit`: 5 passed. `scripts/test_verify.py`:
  50 OK. `scripts/verify_owner_protocol.py` (without mutations): pass, 385 s.

Not run in this task: `scripts/verify_panic_paths.py` (its entry for the
existing harness is expected to report "pass" now), the other loop-contract
harnesses of `src/panic_proofs.rs`, `scripts/source_certificate.py`.

`try_resize`, `try_resize_with`, the per-element branch of
`try_extend_cloned` and the two `try_clone_in` functions call this loop with
other callbacks. They write no owner word themselves; they were not run under
the loop contract in this task.

### Step 7, task B: guards, the whole splice and the whole-owner replacements

Done on 2026-11-27. No product file changed and no contract changed status.

**Splice** (`src/vec/edit_proofs.rs`). The owner comes from `closure_owner`
and the guard from `closure_drain` (any ordered unread range and any tail words
that satisfy `closure_drain_invariant`). The source of every harness ends,
fails or yields on each call, without a bound, and its size hint is an
arbitrary word or an error.

| Site | Function | Harness (`vec::edit::panic_proofs::`) | Assumes | Result |
| --- | --- | --- | --- | --- |
| F1 `edit.rs:450` | `Splice::fill` | `closure_splice_fill_preserves_the_owner_and_pair_invariants` (step 5), now also asserting that `Ok(true)` leaves `len == tail_start` | owner and pair invariant | verified |
| `edit.rs:439` (`tail_start`) | `Splice::move_tail` | `closure_move_tail_preserves_the_owner_invariant_and_the_filled_pair` | owner and pair invariant | verified |
| L31, L32 `edit.rs:592-593`, `edit.rs:591` (`tail_start`) | `Splice::stage_excess` | `closure_stage_excess_preserves_the_owner_invariant_and_the_filled_pair` (`LengthLimit`) and `.._unlimited` | owner and pair invariant | verified |
| L30 `edit.rs:518` | `Splice::try_finish`, whole | `closure_splice_finish_with_a_tail_preserves_the_invariant` (`LengthLimit`) and `.._unlimited` | owner and pair invariant, **and `tail_len != 0`** | verified; not closure evidence while the path is selected by an assumption |

`move_tail` and `stage_excess` keep the pair invariant only from the phase a
completed `fill` leaves, `len == tail_start`. Their harnesses assume nothing
about the phase: they run from every pair state, assert the owner invariant
and the unchanged limit on every return, and assert the pair invariant (and,
for `stage_excess`, `len == tail_start` again) for the states that started in
the phase. On refusal every word is unchanged. `stage_excess` asserts that the
length and `tail_start` move by the same count.

The phase fact at the two call sites inside `try_finish`:

- `fill` returns `Ok(true)` only with `len == tail_start`, from every pair
  state (the harness above).
- No Kani run asserts the fact at the call sites of the actual `try_finish`.
  The method consumes the guard, so a harness reads the state only after the
  guard's drop, and a proof cannot place an assertion inside product code.
  Between the return of `fill` and each call the function writes neither word
  (`try_next`, `try_size_hint`, arithmetic and `try_reserve`): this is a
  reading, not a run.
- The maintained function `splice_operation` is generated from the pinned text
  of `try_finish`; its callees `hole_move` and `stage_operation` require
  `len == tail` and Verus derives it from the `ensures` of `hole_fill`. That
  covers the projection, as before this step.

The whole-`try_finish` harnesses assert the owner invariant after the guard's
drop on every return (success, source error, refusal) and that the length is
at least the old length plus the tail. The addition in `Drain::restore_tail`
is checked in place by the `cfg(kani)` assertion of `wrapping_add`.

The staging loop of `staging_driver::run` has no contract. At a zero-sized
element the staging owner starts with its whole limit as capacity, so the loop
takes at most two turns; the unwinding assertion (`kani::unwind(4)`) checks
that bound, and the cursor loop runs under its existing contract. L32
(`extra.len = 0`) is followed only by the drop of `extra`; no harness can
observe it.

**IntoIter** (`src/vec/ownership_proofs.rs`). The pair it keeps with its
owner is `closure_iter_invariant`: `span.front <= span.back`,
`span.back <= cap` and `len == 0`. `closure_iter` builds an owner from
`closure_owner` and any range, and assumes that pair invariant and nothing
else.

| Method | Harness (`vec::ownership::panic_proofs::`) | Result |
| --- | --- | --- |
| `into_iter` (L34) | `closure_into_iter_preserves_the_invariant` (step 5), now asserting `closure_iter_invariant` | verified |
| `as_slice`, `as_mut_slice`, `as_ref`, `as_mut`, `size_hint`, `len`, `next`, `next_back`, `drop` | `closure_iter_steps_preserve_the_pair_invariant` | verified |
| `try_clone` | `closure_iter_clone_establishes_the_pair_invariant_of_the_copy` | verified |
| `try_clone_from` (the swap at `ownership.rs:252`) | `closure_iter_clone_from_replaces_the_whole_value_under_the_pair_invariant` | verified |
| `default` | `closure_iter_default_establishes_the_pair_invariant` | verified |

**The two whole-owner replacements.**
`metadata_proofs::closure_clone_from_replaces_the_whole_owner_under_the_invariant`
runs `Vec::try_clone_from` (the swap at `vec.rs:700`) on two owners from
`closure_owner` with their own limits: the receiver satisfies the invariant
under its own limit on every return, takes the source's length on success and
keeps every word on refusal; the source is unchanged. The covers show the
replacement path, the in-place path of equal lengths and a limit refusal. The
IntoIter harness above does the same for the pair invariant. The value that
the swap moves out is dropped inside the method, where no harness can read it:
it is the receiver's previous value, word for word.
`closure_whole_value_exchange_keeps_both_invariants` states that exchange on
the two types (`mem::swap` of two values that each satisfy their invariant).
It runs no product statement, so it has no control.

**The callers of the L11 loop.**
`metadata_proofs::closure_resize_callers_preserve_the_invariant` runs
`try_resize`, `try_resize_with` and the per-element branch of
`try_extend_cloned` under the loop contract of task A, with a zero-sized value
whose clone fails or succeeds on every call and with no bound on the request.

**Registration and controls** (`scripts/verify_source.py`). The move-tail and
stage-excess harnesses join `vec-splice-fill`; the two whole-`try_finish`
harnesses are an `EXTRA` invocation of that group marked
`extra_assumption='a retained tail (tail_len != 0)'`. The IntoIter harnesses
and the `Vec::try_clone_from` harness join `owner-metadata`; the L11 callers
join `clone`. Thirteen controls are new, each a product mutation that must end
in a solver counterexample of the named harness:

| Control | Mutation | Harness that must fail |
| --- | --- | --- |
| `closure-vec-splice-fill-phase` | `init::collection::finished` reports a full hole when the source ended | the fill harness (the new phase assertion) |
| `closure-vec-move-tail-reservation` | `move_tail` reserves the hole without the tail | the move-tail harness |
| `closure-vec-stage-excess-length` | L31 publishes one more | the stage-excess harness (`LengthLimit`) |
| `closure-vec-stage-excess-growth` | `stage_excess` never grows | the stage-excess harness (`Unlimited`) |
| `closure-vec-splice-finish-length` | L30 publishes one more | the whole-`try_finish` harness (`LengthLimit`) |
| `closure-vec-splice-finish-move` | `try_finish` skips `move_tail` | the whole-`try_finish` harness (`Unlimited`) |
| `closure-vec-clone-from-swap` | `Vec::try_clone_from` returns without the swap | the `try_clone_from` harness |
| `closure-vec-iter-step` | `Span::next` jumps to the end | the IntoIter steps harness |
| `closure-vec-iter-clone-length`, `closure-vec-iter-default-length` | `into_iter` publishes `usize::MAX` | the IntoIter clone and default harnesses |
| `closure-vec-iter-clone-from-swap` | `IntoIter::try_clone_from` returns without the swap | the IntoIter `try_clone_from` harness |
| `closure-vec-resize-callers-commit` | `try_resize_with_init` drops its guard on success | the L11 callers harness |

**Run**, each `python3 scripts/verify_source.py --group <name> --mutations`
on the tree of this task (Kani 0.68.0, CBMC 6.11.0, CaDiCaL,
`--object-bits 10`):

| Group | Harnesses (main, extra) | Controls | Run time | Result |
| --- | --- | ---: | ---: | --- |
| `vec-splice-fill` | 12 (9 before), 2 with a retained tail | 15 (9 before) | 1,216 s | pass |
| `owner-metadata` | 33 (27 before) | 36 (31 before) | 1,778 s | pass |
| `clone` | 4 (3 before), 4 bounded | 8 (7 before) | 1,392 s | pass |

Every harness verified and every control was detected. Solver times of the
new harnesses: the whole `try_finish` 192 s (`LengthLimit`) and 135 s
(`Unlimited`), stage-excess 50 s and 48 s, move-tail 20 s, the L11 callers
157 s, every IntoIter and replacement harness at most 10 s. Peak
memory was not measured. `python3 scripts/test_verify.py`: 50 OK.
Not run in this task: `scripts/verify_owner_protocol.py`,
`scripts/verify_wrapping_memory.py` (both at the end of step 8),
`scripts/verify_panic_paths.py`, `scripts/source_certificate.py`.

**Not covered by this task.**

| Site | Reason |
| --- | --- |
| the empty-tail branch of `Splice::try_finish` (`while let` over `try_push`) | needs a loop contract; step 8. Until then the whole-`try_finish` harnesses select the other path by an assumption |
| the Drain words at the return of `try_finish`, and the phase fact at its two call sites, on the actual function | not observable by a harness (above) |
| L32 `edit.rs:593` | not observable (above) |
| `try_extend_fallible`, `try_extend`, `try_from_iter_in`, `try_from_fallible_iter_in` | a `while let` over the source without a contract; step 8 |
| `IntoIter::try_clone_in`, `Vec::try_clone_in`, `IntoIter`'s `Debug` | not run |
| `Splice`'s and `Drain`'s iterator methods on a Splice, `Drain::as_slice`, the `Debug` impls | read-only or delegated to the Drain steps of step 5; not run separately |

### Step 8 (task C): loop contracts on three more product loops

Done on 2026-11-27 for three loops; two loops are not covered (below). Three
product lines were added, each a `cfg(kani)` attribute; no contract changed
status.

**What Kani 0.68 accepts.** A `kani::loop_invariant` compiles on `while`,
`while let`, `loop` and `for` over a `usize` range (the unknown U1 and U2 of
the design). The macro rewrites `while let` to `loop { match .. }`, and `for`
to an index loop over Kani's own model of the iterator
(`kani::KaniIntoIter`): the `core` range iterator is not executed under the
contract. A separate check on a disposable crate (kept locally under
`target/verification/i16/step8/range/`) verifies, for every pair of words
`a <= b`, that the model of `a..b` runs `b - a` turns with the index
`a + turn`; for `a > b` the model's length subtraction fails verification
(`library/kani_core/src/iter.rs:142`), where `core` runs no turn. The product
computes `end - start` with a checked subtraction before its loop.

**The attributes** (the whole product change):

| File, loop | Attribute |
| --- | --- |
| `src/vec/convenience.rs`, the `for i in start..end` of `try_extend_from_within` | `#[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(original <= guard.owner.len() && guard.owner.len() - original == kani::index))]` |
| `src/vec/convenience.rs`, the `while` of `try_resize_owned` | `#[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(original <= guard.owner.len() && guard.owner.len() <= last))]` |
| `src/vec.rs`, the `while let` of `try_extend_fallible` | `#[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(original <= guard.owner.len() && guard.owner.len() <= guard.owner.capacity() && guard.owner.capacity() <= guard.owner.max_len() && guard.owner.max_len() == on_entry(guard.owner.max_len()) && !guard.owner.as_ptr().is_null()))]` |

Each reads the owner through `&self` getters only, for the reason found in
task A. The loop of `try_extend_fallible` calls `try_push`, which writes the
pointer and the capacity through pointers of its own; the inferred write set
is then the whole owner (`goto-instrument` lists a whole-object target), so
the invariant restates what the loop keeps of every word: the order of the
three counts, the unchanged limit and a non-null pointer. `kani::index` is
the count of completed turns of the `for` loop.

By a text search of the proof files and of the product callers of the three
functions, no existing harness reaches one of these loops in a Kani run with
loop contracts: the bounded harnesses of step 6 run without the cfg, and
`scripts/verify_wrapping_memory.py` and the `scripts/verify.py` Kani
selections do not pass it. The other groups of `scripts/verify_source.py`
were not rerun on this tree.

**Harnesses** (`src/vec/metadata_proofs.rs`, all from `closure_owner` only,
every word, `LengthLimit` with any limit and `Unlimited`):

| Store | Function | Harness (`vec::metadata_proofs::`) | Inputs | Solver time |
| --- | --- | --- | --- | ---: |
| L18, L19 `convenience.rs:215`, `:235` | `try_resize_owned` | `closure_resize_owned_preserves_the_invariant` | any requested length; a zero-sized value whose clone fails or succeeds on every call | 21 s |
| L16 `convenience.rs:130` | `try_extend_from_within` | `closure_extend_from_within_preserves_the_invariant` | both endpoints of any `Bound` form; the same value type | 44 s |
| (through C2 and L14) | `try_extend_fallible` | `closure_extend_fallible_preserves_the_invariant` | a source that ends, fails or yields on every call | 26 s |
| (the same loop) | `try_extend`, `try_from_iter_in`, `try_from_fallible_iter_in` | `closure_iterator_entry_points_preserve_the_invariant` | a `core` iterator and a fallible source without a bound | 94 s |

Each asserts the invariant and the unchanged limit on every return; the
error returns go through the `SuffixGuard`. `try_resize_owned` asserts the
exact length, `try_extend_from_within` the count of the normalized range.
The covers show growth, a clone or source failure and a limit refusal.

**Pins changed.**

| Pin | Change |
| --- | --- |
| `scripts/callsite_projection.py`, `RESIZE_OWNED` | the attribute text inside the pinned body of `try_resize_owned` |
| `tools/panic-audit/src/main.rs` | `OWNER_INVARIANTS` lists the four predicates (the one of task A and the three above), each accepted as exact text at its loop only; the reviewed getters are `len`, `capacity`, `max_len` and `as_ptr` of `Vec<T, P, L>`, each compared with its whole definition and required exactly once. Unit tests: each predicate is refused at another file or function and with one more conjunct; six changed getter bodies are refused |

**Registration.** A new group `vec-element-loops` in
`scripts/verify_source.py` holds the four harnesses and six controls
(`closure-vec-resize-owned-loop-length`, `-last-length`,
`closure-vec-extend-within-loop-length`, `-reservation`,
`closure-vec-extend-fallible-length`,
`closure-vec-iterator-constructor-length`): each makes one store publish a
wrong length or drops the reservation, and must end in a solver
counterexample. The group is not in `FOUNDATION_GROUPS` of
`scripts/source_certificate.py`; the certificate does not run it.

**Run.**

- `python3 scripts/verify_source.py --group vec-element-loops --mutations`:
  pass in 1,688 s; 4 of 4 harnesses verified, 6 of 6 controls detected.
- Machine code. The four benchmark executables built from an export of the
  commit before this step (`71ca6e5`) and from an export of this tree, in two
  directories of equal path length: 851, 728, 668 and 594 function bodies,
  all identical (only first 0, only second 0, each). Built one after the
  other in the same directory, the four files are byte-identical.
- `cargo fmt --check`: clean. `cargo test --locked --offline --features std`:
  460 passed, 0 failed. `cargo clippy --locked --offline --lib` with
  `--all-features` and with `--no-default-features`, `-D warnings`: clean.
- `cargo test` of `tools/panic-audit`: 5 passed. `scripts/test_verify.py`:
  50 OK.
- `scripts/verify_owner_protocol.py --mutations` on this tree: pass,
  1,299 s, 65 results, `source_closure_complete`, no reused prerequisite, 26
  actual-Rust harnesses and 3 staging harnesses, as before step 7.
- `scripts/verify_wrapping_memory.py --mutations` on this tree: pass, 626 s,
  9 controls detected; 53 modular calls, 26 established and 27 stated, as
  before.

Not run: `scripts/verify_panic_paths.py`, `scripts/source_certificate.py`,
`scripts/verify.py`, and the other groups of `scripts/verify_source.py` on
this tree.

**Not covered: two loops.**

| Loop | What was run | Result |
| --- | --- | --- |
| the empty-tail `while let` of `Splice::try_finish` (`edit.rs:467`) | An invariant of the form used for `try_extend_fallible`, in a disposable copy, with a whole-`try_finish` harness. `goto-instrument --dfcc` was killed by the kernel for memory once (another verifier was running), and under a 9.5 GB address-space limit it ended with "Out of memory" after 172 s with the cursor-loop contract compiled in and after 168 s without it | no CBMC run took place; the attribute was not added. The branch keeps the bounded harness of step 1 (at most two values) and the whole-`try_finish` harnesses keep their path assumption |
| the `loop` of `Buffer::collect_rest` (`buffer.rs:140`) | An invariant that calls a helper of the proof module on the whole owner, in a disposable copy, with an unbounded source and both loop contracts (this loop and the cursor loop of `init::collection::fill` that it calls) | no result: CBMC was stopped after about 40 minutes of symbolic execution. The instrumented program lists, for the outer loop, targets built by casting the owner and source pointers to the write-set types of the contract library (the inner loop's instrumentation is part of the outer loop's body); the attribute was not added. `collect` and `collect_rest` keep the two-value harness of step 4 |

A loop contract on a product loop changes what every Kani run with
`--cfg jzap_loop_contracts` and `-Z loop-contracts` does at that loop
(abstraction in place of unwinding). For the two loops above this would also
have reached existing harnesses that assert exact contents or counts
(`proofs::collected_slice_reallocation_preserves_values` and the two-value
collect harness in `buffer`; `empty_tail_splice_publishes_past_the_tail_start`
in `vec-splice-fill`).

`try_write_vectored` (L22, `u8` only) stays out of scope and is not covered.

**Sites after steps 4 to 8** (line numbers of this tree).

| Evidence | Sites |
| --- | --- |
| Closure harness at a zero-sized element (only the shared invariant, or the guard's pair invariant, assumed) | the constructors `new`, `empty` and their `*_in` forms, the capacity constructors, `try_from_slice_in`, the two adopting constructors (unit storage), `try_from_array_in` (L21), `try_into_flattened`; L1-L10, L11 (direct and through its callers), L12 (at `[(); 1]`), L13-L15, L16, L17, L18, L19, L20, L23 (through retain and dedup), L24-L29, L31, L33, L34; S1/C3; F1, F2; C1, C2; the two writes of `tail_start`; `try_extend_fallible` and its three entry points; the `IntoIter` methods; the two whole-owner replacements; Buffer `new`, `reserve`, `push`, `append`, `finish` |
| The same, and at four sized elements with the storage functions stubbed | C1 and C2 through `try_reserve`, `try_reserve_exact`, `grow`, `reserve_length`, `try_shrink_to`, `grow_for_push`; the capacity constructors; Buffer `reserve` and `finish` |
| Harness with an extra assumption, not closure evidence | L30 `edit.rs:518` (the whole `try_finish` assumes `tail_len != 0`; the store is reached only on that path); the empty-tail branch of `try_finish` (at most two values); Buffer `collect` and `collect_rest` (a source of at most two values); the bounded harnesses of step 6 for L11, L16, L18 and L19, now beside their closure harnesses |
| Run by a harness that cannot observe it | L32 `edit.rs:593` |
| No harness | L22 `convenience.rs:426` (`u8` only); `try_write_fmt` and its `Writer`; `Vec::try_clone_in` and `IntoIter::try_clone_in`; the `Debug` impls; `Buffer::drop`; the `Vec::from_raw_parts` calls outside `src/vec` |

As before: every instantiation is a zero-sized element with `Unmetered`
(one exchange fixture with `Budget::Limited`), the capacity paths also at four
sized elements with stubbed storage; no pointer-touching writer runs at a
sized element for every word, and no `needs_drop` path runs.

### Step 9: the closure check and the two approved bases

Done on 2026-11-28. No product file changed: `git diff cc45c14 -- src
':!src/**/*proofs.rs'` is empty. Four contracts changed status, all to
`instantiated-kani`; none to `trust-boundary`.

**Task 1: the Buffer lends for a source without a bound.** The WIP commit
`cc45c14` had two uncompiled harnesses. Kept: the open source and both
harnesses. Changed: the `collect` harness binds the reservation as
`let Ok(reserved_end) = owner.reserve(lower, lower) else`, so that the producer
of the end can be pinned, and asserts the invariant after the reservation.

| Harness (`boxed::buffer::proofs::`) | Lend | End | Solver time |
| --- | --- | --- | ---: |
| `closure_collect_lend_preserves_the_invariant_for_every_unit_owner_and_open_source` | `collect` | `reserve(lower, lower)` for any hint | 4.1 s |
| `closure_collect_rest_lend_preserves_the_invariant_for_every_unit_owner_and_open_source` | `collect_rest` | the capacity word | 2.7 s |

Each makes the lend itself on a `closure_owner` (`T = ()`), with a source
that ends, fails or yields on every call and no bound on the count; the
cursor loop of `init::driver::run` runs under its existing contract
(`--cfg jzap_init_loop_contracts`; the log lists its `loop_invariant_base`
and `loop_invariant_step` checks). Each asserts the Buffer invariant on every
exit. A harness cannot enter `collect` at the lend, so the correspondence is
pinned: `caller_bindings.LEND_HARNESSES` lists, per lend, the product
statements and the harness statements (compacted, without comments); each
occurs exactly once and in order, and the harness lend is the product lend
with `owner.` for `self.` (checked in `caller_bindings.check` and by a unit
test with six mutated texts). The state at the lend is any valid owner; in the
product it is reached only through writers that keep the invariant (the
closure below). Registration: a second `EXTRA` invocation of the `buffer`
group with that cfg; two controls, each detected:
`closure-buffer-collect-lend-end` (`reserve` admits one more than it
reserved) and `closure-buffer-collect-rest-lend-publication` (the fill
publishes `usize::MAX`).

**Task 2.** `vec-element-loops` is in `FOUNDATION_GROUPS` and in the
direct-source plans of `scripts/verify.py` (areas `vec`, `foundation`,
`all`). The direct-foundation stage pinned 57 controls; that pin had not been
updated since before step 1 (58 controls after step 1, 136 after step 8), so
the stage would have failed on it. It is now `FOUNDATION_CONTROLS = 144`
(136, the two lend controls, the six of `vec-element-loops`), and a unit test
keeps it equal to the count in `verify_source.CONTROLS` and requires every
group with a closure harness to be one the certificate runs.

**Task 3: `scripts/owner_closure.py`.** Sites, from the scanner inventory of
`caller_bindings.py`: every struct literal of the owner, every assignment to
an owner word (`Vec`: `len`, `cap`, `limit`; `Buffer`: `len`, `cap`,
`layout`), as a member place or through a local reference (`*cap` in
`grow_for_push`), every `state-lend` row, and, from the unsafe-operation
scanner, every call of `Vec::from_raw_parts` (another spelling of a
`from_raw_parts` path that is not a known non-owner one fails). The owner
fields are private and the owner modules include no non-proof file by
`#[path]` (both checked), so only these files can write the words. The
table `SITES` maps each site (owner, kind, file, impl, function, expression,
occurrence) to harnesses or to `trust-boundary` (an item of the fixed list,
only for the literal of a `pub unsafe fn`), `other-unit:<n>`,
`not-instantiable` (checked: the impl is `Vec<u8, ..>` or `String`),
`unobservable` (with the argument) or `uncovered`.

The script fails on a site without an entry, an entry without a site, a
harness that is not in a `verify_source.py` group of `FOUNDATION_GROUPS`, a
changed fixture helper (the exact `kani::assume` list of `closure_owner`,
`closure_sized_owner`, `closure_iter`, `closure_drain`, `closure_extract` and
Buffer's `closure_owner`, and the owner and pair invariants they assume, are
pinned) and an extra-assumption harness of `verify_source.EXTRA` that it does
not list. Admissibility is read from the proof source: the harness and every
proof function or macro it names (module-aware, transitively, the pinned
helpers excluded) contains no `kani::assume` or `any_where`, builds no owner
by a literal or `from_raw_parts`, stores to and lends no owner word (except the
pinned lend statements above), and a writer harness takes its owner from a
helper unless the function writes an owner it creates itself (pinned:
`let mut result = Self::empty(policy, limit);` in `try_from_array_in`).
Extra-assumption harnesses (the four `closure_bounded_*`, the two-value
Buffer collect, the two whole-`try_finish`) count for no site, with one
exception: the whole-`try_finish` harnesses cover L30
(`self.drain.owner.len = next`), because the store is only on the
`tail_len != 0` path (checked: the `if self.drain.tail_len == 0` branch ends
in `return Ok(())` and writes no owner word, and `tail_len` is not written
before the store) and their only extra assumption is exactly
`kani::assume(tail_len != 0)`. They cover nothing on the empty-tail path,
which has no site of its own (it calls `try_push`).

Proof-only change for this check: the ExtractIf drop harness assumed its pair
state inline; the two assumptions are now the helper `closure_extract`, as
for `closure_drain`. `vec-extraction` was rerun.

Output of `python3 scripts/owner_closure.py --controls`:

| Owner | Closed at `T = ()` | Sites | Dispositions |
| --- | --- | ---: | --- |
| `Buffer` | **yes** | 8 | 8 harness: the constructor `new`; `reserve` (`cap`, `layout`), `push`, `append` and `finish` (`layout`); the lends of `collect` and `collect_rest` |
| `Vec` | **no** | 54 | 47 harness, 2 unobservable, 2 not-instantiable, 1 trust-boundary, 2 other-unit:4 |

| Vec site | Disposition | Reason |
| --- | --- | --- |
| `src/vec/ownership.rs:30`, the literal of `Vec::from_raw_parts` | trust-boundary (public unsafe caller) | the words are the arguments of the `pub unsafe fn`; each library call is a site of its own |
| `src/vec/convenience.rs:373`, `try_into_flattened` calls `Vec::from_raw_parts` | harness | `closure_flatten_establishes_the_invariant_of_the_element_owner` at `[(); N]` |
| `src/deque.rs:521`, `VecDeque::into_vec` calls `Vec::from_raw_parts` | **other-unit:4, blocks** | the deque's ring words |
| `src/deque.rs:578`, `VecDeque::try_from_std_in` calls `Vec::from_raw_parts` | **other-unit:4, blocks** | words from the deque's adoption of a std value |
| `src/string/convert.rs:218`, `String::from_raw_parts` calls `Vec::from_raw_parts` | not-instantiable | a `Vec<u8>` only; it forwards the words of the public unsafe `String::from_raw_parts` |
| `src/vec/convenience.rs:426`, L22 `try_write_vectored` | not-instantiable | `Vec<u8>` only |
| `src/vec/convenience.rs:248`, L20 `try_into_array` | unobservable | followed only by the read of the array and the drop of the consumed owner |
| `src/vec/edit.rs:593`, L32 `stage_excess` (`extra.len = 0`) | unobservable | followed only by `Ok(())` and the drop of the local staging owner |
| every other constructor, write and lend (47) | harness | the harnesses of steps 4 to 8, each admissible; L30 under the path assumption above |

Sized capacity paths (`u8`, `u64`, `[u64; 200]`, a 64-aligned 64-byte type,
storage stubbed): for Buffer `reserve` and `finish`; for Vec the six stubbed
harnesses of `try_reserve`, `try_reserve_exact`, `grow`, `reserve_length`,
`try_shrink_to` and the capacity constructors. The stubbed push-growth
harness is not admissible: it makes the two stores of `try_push`
(`owner.ptr = ptr`, `owner.cap = words`) itself and that text is not pinned.

Controls, each detected: a second, unmapped `self.len` store in
`Buffer::push` (the script fails), a `kani::assume` added to the Buffer push
harness (Buffer not closed), the Buffer push harness removed from its group
(the script fails), the `collect_rest` lend mapped to `other-unit:9` (Buffer
not closed). Unit tests also refuse a stale entry, a missing entry, a
`trust-boundary` on a write, an unknown harness, an extra-assumption harness
used for another site and the path assumption used for another site.

Not decided by the script: an early `return` on a nondeterministic value
restricts inputs like an assumption and is not detected by the text check;
the scanner channels that step 3 lists as not recorded remain so; the guard
words (`tail_start`, `tail_len`, the `Extraction` and `Compaction` cursors)
are not input sites (their constructors and writers have harnesses or are
closed state types, but this script does not map them).

**Task 4: the bases.** `premise_status.py` has the dispositions
`instantiated-kani` and `trust-boundary` beside the three before;
`source_certificate.py` counts all five, prints them and the instantiations,
and is complete only with no `premise-stated-not-proved` and no `unproved`
row. The certificate runs `owner_closure.report` and `check_instantiated`,
which fails when a contract has `instantiated-kani` while its owner is not
closed, when its maintained `requires` is not exactly the owner invariant
(compared as text with `{len}<={cap},byte_valid({cap},size)` plus one
`call_requires` per named callback), or when a bound row is outside a
function of the owner generic in its element type.

| Contract | Rows | Maintained `requires` | Old | New |
| --- | ---: | --- | --- | --- |
| `buffer_reserve` | 5 | `len<=cap, byte_valid(cap, size)` | stated | instantiated-kani |
| `buffer_push` | 3 | the same | stated | instantiated-kani |
| `buffer_finish` | 5 | the same | stated | instantiated-kani |
| `buffer_collect` | 4 | `initial<=initial_cap, byte_valid(initial_cap, size)` and two `call_requires` | stated | instantiated-kani |

Instantiations: `T = ()` for every method and lend (`Unmetered`); `T = u8`,
`u64`, `[u64; 200]` and a 64-aligned type for `reserve` and `finish` with the
storage functions stubbed. The harness invariant
(`layout::array::<T>(cap) == Ok(layout)`) implies the byte bound of the
maintained `requires`.

Considered and left stated: `reservation_before_bulk_write` (Buffer::append;
its `requires` is `len <= cap <= limit`, Buffer has no limit), `buffer_span`
(its rows include the unsafe blocks of `init::collection`, shared with the
Vec callers `Splice::fill` and `stage_batch`, and its `requires` adds
`count <= cap - initial`), `empty_buffer` (already `no-premise`), every Vec
contract (Vec is not closed). For `trust-boundary` no contract qualifies:
`raw_parts_owner` binds the literal of `Vec::from_raw_parts`, which library
callers in `src/deque.rs` also reach; `adopted_owner` also requires the
budget invariant; `capacity_bytes` rests on `Capacity::from_validated_raw`,
a `pub(crate)` unsafe fn.

**Row counts.** Computed without the link stage: the certificate's own
`obligations` and `obligation_counts` on the binding lists, with the
verified set composed as in `source_certificate.main`; before with
`premise_status.py` of `cb8565b`, after with this tree. Owner rows: the
fresh `verify_owner_protocol.py --mutations` run below. Area rows: the
local summaries of bindings-only runs of 2026-11-27 (String, shared, B-tree,
hash, heap, deque, scratch); no area source file or binding script changed in
git since `63dc3b7`, but those summaries were not regenerated for this step.
The script is kept locally as `target/verification/i16/step9/counts.py`.

| Disposition | Before | After |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | — | 17 |
| trust-boundary | — | 0 |
| premise-stated-not-proved | 1,040 | 1,023 |
| unproved | 36 | 36 |
| total | 1,181 | 1,181 |

The 17 moved rows are exactly those of the four contracts above (accounting
calls, state publications and unsafe blocks in `src/boxed/buffer.rs`); no
other row changed. The 36 unproved rows are an artifact of this computation:
their contracts are `kani:` harnesses and `direct:` targets
(`deque::proofs::*`, `string::proofs::scalar_encoding_*`,
`direct:shared-numeric`, `direct:budget-admit`, the heap, hash-set and
scratch scenarios) whose names the bindings-only summaries do not list as
verified; a certificate run fills them from its Kani stages. The certificate
itself was not run.

**Run.**

- `python3 scripts/verify_source.py --group buffer --mutations`: pass, 390 s;
  10 + 2 (stubbed) + 2 (lend) harnesses, 18 of 18 controls detected.
- `python3 scripts/verify_source.py --group vec-extraction --mutations`:
  pass, 61 s; 3 harnesses, 2 controls detected.
- `python3 scripts/owner_closure.py --controls`: the output above, 4 of 4
  controls detected.
- `python3 scripts/verify_owner_protocol.py --mutations`: pass, 1,056 s,
  65 results, owner composition 566 verified and 0 errors,
  `source_closure_complete`, no reused prerequisite; bindings 480 (91 state
  writes, 10 lends, 132 constructor fields, 181 unsafe callers), unchanged.
- `python3 scripts/test_verify.py`: 56 OK.

Not run: `scripts/source_certificate.py` (any stage), the other groups of
`verify_source.py` (their harness texts did not change; `vec-element-loops`
was last run in step 8), `scripts/verify_panic_paths.py`,
`scripts/verify_wrapping_memory.py`. The certificate stays incomplete: 1,023
rows are `premise-stated-not-proved`.

## Unit 4: VecDeque

The design report (`target/verification/i16/designs/unit-4-no-product-change.md`,
local) was written from reading only. Its finding 1 (`try_shrink_to` left
`head == cap` for an empty ring) was fixed with an owner-approved product
change in `09e9247`; since then every head store keeps `cap > 0 => head < cap`
by the geometry kernels (`retreat`, `allocated_physical`, `physical`,
`grown_head` all ensure `out < cap`), and the shrink success path stores 0
when the ring moved or is empty. The steps below follow the design's
section 6 (B to E).

**The invariant** (`closure_invariant` in `src/deque/closure_proofs.rs`, read
from the owner's words):
`len <= cap && cap <= limit && layout::array::<T>(cap).is_ok() &&
(if size_of::<T>() == 0 || cap == 0 { head == 0 } else { head < cap })`.
At `T = ()` it is `len <= cap <= limit && head == 0`. The VecDeque struct
literals are `new`, `empty`, `from_vec` and `clone_to`; its words are
`head`, `len`, `cap` and `limit` (`ptr` is not an invariant word; `limit` is
never assigned).

### Step B: closure harnesses without a new loop invariant

Done on 2026-11-28. No product file changed: only `src/deque/proofs.rs` (one
`#[path = "closure_proofs.rs"] mod closure;`) and the new proof file
`src/deque/closure_proofs.rs`; no contract changed status.

**Fixtures.** `closure_deque::<T, P, L>` builds an owner of zero-sized elements
from arbitrary `cap`, `head` and `len` words under the given policy and limit
and assumes `closure_invariant` and nothing else. `closure_vec_owner` builds a
`Vec` of zero-sized elements with `Vec::from_raw_parts` from arbitrary length
and capacity words and assumes only the Vec invariant
`len() <= capacity() <= max_len()` (the reviewed one-expression getters of
`src/vec.rs`); its owner is Vec. `closure_exit` asserts the invariant and the
unchanged limit.

| Harness (`deque::proofs::closure::`) | Sites run | Instantiation | Solver time |
| --- | --- | --- | ---: |
| `closure_empty_constructors_establish_the_invariant` | literals of `new`, `empty` (`new_in`, `with_limit`, `with_limit_in`, `Default`, `TryDefault`) | `()`, `u8`, `u64`, `[u64; 200]`, a 64-aligned type | 3.8 s |
| `closure_capacity_constructors_establish_the_invariant` | `empty` through the four capacity constructors | `()` | 2.2 s |
| `closure_reserve_preserves_the_invariant` | `grow`: `head`, `cap` (`try_reserve`, `try_reserve_exact`, every `additional`) | `()` | 11.1 s |
| `closure_push_preserves_the_invariant` | `try_push_back`, `try_push_front` and the `_mut` forms | `()` | 31.2 s |
| `closure_pop_preserves_the_invariant` | `pop_front`, `pop_back`, `try_pop_*_if`, `swap_remove_*` | `()` | 7.6 s |
| `closure_truncate_preserves_the_invariant` | `truncate`, `clear` | `()` | 0.9 s |
| `closure_make_contiguous_preserves_the_invariant` | `make_contiguous` | `()` | 1.5 s |
| `closure_shrink_preserves_the_invariant_of_a_unit_owner` | `try_shrink_to`, `try_shrink_to_fit` (return before any write) | `()` | 0.9 s |
| `closure_insert_preserves_the_invariant` | `try_insert`, `try_insert_mut` (and `grow`) | `()` | 13.1 s |
| `closure_remove_preserves_the_invariant` | `remove` | `()` | 1.1 s |
| `closure_rotate_preserves_the_invariant` | `rotate_left`, `rotate_right` | `()` | 1.0 s |
| `closure_append_preserves_the_invariant_of_both_owners` | `try_append` (two owners, own limits) | `()` | 5.4 s |
| `closure_split_off_preserves_the_invariant_of_both_owners` | `try_split_off` (the fresh `result` from `empty`) | `()` | 2.8 s |
| `closure_drain_preserves_the_invariant` | `drain`, `Drain::drop` (`Finish`); any bounds; forget, `next`, `next_back` or drop | `()`, `kani::unwind(2)` | 8.6 s |
| `closure_clone_establishes_the_invariant_of_the_copy` | literal and store of `clone_to` (bitwise path) | `()` | 2.4 s |
| `closure_clone_from_preserves_the_invariant_of_both_owners` | bitwise path of `try_clone_from` | `()` | 8.1 s |
| `closure_extend_copy_preserves_the_invariant` | `try_extend_copy`, a slice of every length | `()` | 5.8 s |
| `closure_resize_preserves_the_invariant` | bitwise branch of `try_resize` | `()` | 5.7 s |
| `closure_from_vec_establishes_the_invariant` | literal of `from_vec`, from `closure_vec_owner` | `()` | 0.6 s |
| `closure_into_vec_establishes_the_vec_invariant` | `into_vec` calls `Vec::from_raw_parts` (V1); asserts the Vec invariant of the result | `()` | 2.9 s |
| `closure_adopting_constructor_establishes_the_invariant_for_unit_storage` | `try_from_std_in` calls `Vec::from_raw_parts` (V2), then `from_vec` | `()` | 3.0 s |
| `sized::closure_capacity_constructors_establish_the_invariant_of_every_sized_owner` | `grow` from an empty owner (`old == 0`, no copy) through `try_with_capacity_in`, `try_with_capacity_and_limit_in`; `storage::reallocate` and `storage::deallocate` stubbed | `u8`, `u64`, `[u64; 200]`, the aligned type | 20.8 s |

`()` has a copy witness (`scalar!` in `src/clone.rs`), so `clone_to`,
`try_clone_from`, `try_resize` and `try_extend_copy` take their bitwise paths
at this instantiation. std's `VecDeque::from(Vec<()>)`, std's
`make_contiguous` at a zero-sized element (it sets `head = 0`) and
`Vec::from(VecDeque<()>)` ran without unwinding bounds. Covers satisfied:
growth and refusal of the reserve and push harnesses, a nonempty pop and drain,
a nonempty into_vec and from_vec, acceptance and refusal of the adopting
constructor; the refusal cover of the adopting constructor under `Unlimited`
is unreachable (`length > usize::MAX`).

**Not run by a harness of this step.** The retain loop store (`Repair::drop`,
W30, step C); `IntoIter::fold` (`Retire::drop`, step D: unobservable); the
non-bitwise paths of `clone_to` and `try_clone_from`, which go through
`into_vec`, Vec's own writers and `from_vec` (each a site of its own); the
loops of `try_resize_with` and `try_extend` over `try_push_back` (no direct
store); every sized ring path that touches storage; `needs_drop` paths and
metered policies.

**Registration.** `scripts/verify_source.py`: a new group `deque-closure`
(loop contracts on, as every group), 21 harnesses in its main invocation and
the sized harness in an `EXTRA` invocation (`-Z stubbing`,
`--cfg jzap_closure_stubs`), and 22 controls, one per harness. Each control
mutates one product statement in a disposable copy and must end in a solver
counterexample of the named harness: the literal of `empty` or of `from_vec`
stores head 1; the capacity constructor stores head 1; `grow` takes
`needed - 1` (or, for the sized harness, `needed + 1`) as the exact capacity;
the stores of push_back, pop_back, truncate, insert, remove, append,
split_off, `Finish::drop` (`end + tail`), clone_to, try_clone_from,
extend_copy and try_resize publish a wrong length; make_contiguous returns a
slice of `cap` elements; try_shrink_to drops its zero-size return;
rotate_left refuses `n == len`; into_vec passes `len + 1`; try_from_std_in
drops its `source.len() > max` refusal. `scripts/source_certificate.py`:
`deque-closure` is in `FOUNDATION_GROUPS`, `FOUNDATION_CONTROLS = 166`.
`scripts/verify.py`: the deque area's Kani job selects the nine model
harnesses by exact name, so `deque::proofs::closure::` does not change its
selection or count (as `scripts/verify_deque.py`, which now passes `--exact`
and the nine names); `deque-closure` is in the direct-source plans of the
areas `deque`, `foundation` and `all`. Unit tests in `scripts/test_verify.py`
keep the two harness lists equal and the group in those plans.

**Run** (Kani 0.68.0, CBMC 6.11.0, CaDiCaL, `--object-bits 10`; each on a
copy of this tree):

- `python3 scripts/verify_source.py --group deque-closure --mutations`: pass,
  864 s; 21 of 21 and 1 of 1 harnesses verified, 22 of 22 controls detected.
- `python3 scripts/verify_deque.py --kani --mutations`: pass, 682 s;
  9 of 9 Kani harnesses (`--exact`), 11 compiled mutations, 48 caller
  controls, maintained callers 388 verified and 0 errors.
- `python3 scripts/test_verify.py`: 64 OK.
- `python3 scripts/owner_closure.py --controls`: unchanged; Buffer closed, Vec
  not closed (the two `other-unit:4` calls), 4 of 4 controls detected. The
  script does not know VecDeque yet (step D).
- `cargo fmt --all --check`: clean.

Peak memory was not measured. Not run in this step:
`scripts/verify_owner_protocol.py`, `scripts/verify_wrapping_memory.py`, the
Miri deque checks, `scripts/source_certificate.py`.


### Step C: the retain loop invariant does not verify without a product addition

Run on 2026-11-28; not committed to the product. No product file changed in
this step, so no machine-code comparison was made; `src/deque/edit.rs`, the
`deque_callers.py` body pin, the `verify_deque.py` review hash and
`tools/panic-audit` are as at step B. The store of `Repair::drop` (W30,
`src/deque/edit.rs:249`) stays without a harness.

**What was run.** In a copy of the tree, the design's attribute on the
`while let` of `try_retain_mut`:

```
#[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(guard.state.valid_for(guard.owner.len()) && guard.owner.len() <= guard.owner.capacity() && guard.owner.capacity() <= guard.owner.max_len() && guard.owner.max_len() == on_entry(guard.owner.max_len())))]
```

(accepted by the extended panic-audit grammar of that copy, which reviewed
`VecDeque::len`, `capacity` and the non-inline `max_len` as exact texts), and a
harness `closure_retain_preserves_the_invariant`: a `closure_deque` owner of
every length under both limit policies, a callback that keeps, removes or
fails on every call, `try_retain_mut` and `try_retain`, the invariant asserted
on every return. Kani 0.68.0, CBMC 6.11.0, CaDiCaL, `--object-bits 10`,
`--cfg jzap_loop_contracts -Z loop-contracts`: **verification failed** after
32 s; the four failed checks are "null reference produced" at
`src/deque/edit.rs:258` (`&mut *p`, the callback's argument, with `p` from
`guard.owner.slot(read)`), one per instantiation.

**Cause, isolated.** `goto-instrument --show-goto-functions` on the kept
program lists the loop's inferred write set: `guard.state.read` and
`guard.state.write`, and, for each of five pointers to the owner (`&*self` and
four pointers loaded from `guard.owner`), the
owner pointer cast to the `Compaction` type with the fields `read` (offset 0)
and `write` (offset 8), eight bytes each. Under this toolchain
`VecDeque<(), Unmetered, L>` has `ptr` at offset 0, `cap` at 8, `head` at 16,
`len` at 24 and `limit` at 32 (`mem::offset_of!`), and `Compaction` has `read`
at 0 and `write` at 8. So the contract havocs `ptr` and `cap` of the owner at
loop entry. The invariant restates `cap` (`len <= cap <= max_len`); nothing
restates `ptr`, and the havocked pointer may be null.

| Variant (each in a disposable copy) | Result |
| --- | --- |
| the design's invariant (above) | failed: null reference at `edit.rs:258`, 32 s |
| `guard.state.valid_for(on_entry(guard.state.remaining()))`, which reads no owner word | failed: the same write-set targets (from `&*self`), the null reference and the exit assertion `closure_invariant` |
| the design's invariant `&& !guard.owner.probe_ptr().is_null()`, with a temporary `#[cfg(kani)] pub(crate) fn probe_ptr(&self) -> *const T { self.ptr.as_ptr() }` added to `src/deque.rs` | verified, 31 s |

The targets come from the loop body, not from the invariant's form, and the
one fact missing is that `ptr` is not null. VecDeque has no one-expression
getter of `ptr`: its `&self` methods that read it (`as_slices`, `iter`, `get`,
`front`, ...) compute through the ring geometry and slice constructors. The
only fix found is a new `cfg(kani)` getter in a product file, which this step
does not make (owner instruction for unit 4); it is put to the owner. With a
getter, the predicate would be the design's with `!guard.owner.<getter>().is_null()`
added, as for `try_extend_fallible` in unit 1 step 8.

The harness and the attribute are kept locally
(`target/verification/i16/unit4/c/kept/`); the logs and the write-set listing
are in `target/verification/i16/unit4/c/`.

### Step D: the closure check for VecDeque and the joint closure

Done on 2026-11-28. No product file changed.

**`scripts/owner_closure.py`.**

- `OWNERS['VecDeque']`: struct `src/deque.rs`, words `head`, `len`, `cap`,
  `limit`, the invariant text of `closure_invariant` pinned. `owner_file` and
  `check_privacy` cover `src/deque.rs` and `src/deque/`. The struct-literal
  and store checks of `admissible` include `VecDeque` and `head`.
- A borrow or pattern binding of a VecDeque word in the deque files fails
  (`caller_bindings` refuses `len`, `cap` and `limit` outside the foundation
  area; `head` is checked here).
- `HELPERS` adds `closure_deque` (assumes `closure_invariant`) and
  `closure_vec_owner` (assumes the Vec invariant through the getters); the
  three Vec getters it reads are pinned as whole definitions of `src/vec.rs`.
  `HELPER_OWNERS` names the owner each helper assumes.
- **Joint closure.** A harness counts for a site of owner O only if every other
  owner whose helper it uses is closed (a harness may assume O's own
  invariant: the inductive step). The closed set is the greatest fixpoint,
  starting from all owners.
- **Dead stores.** 15 stores cannot execute at `T = ()`. Each is mapped to the
  harness of its function with a `dead` guard that the script checks in the
  comment-stripped body: `enclosed` (every occurrence inside
  `if mem::size_of::<T>() != 0 {`, or inside `if kind != 0 {` /
  `if self.head.get() != 0 {` for `make_contiguous` and `normalize`, where
  `head == 0` at `T = ()` makes the ring one segment) or `return` (an
  `if .. mem::size_of::<T>() == 0 .. { return ..; }` at the top level of the
  body precedes the store: `try_shrink_to`, `rotate_left`, `rotate_right`).
  The output marks them `[not executed at T = ()]`: no mutation of such a
  store is detectable at this instantiation.
- **`Retire::drop`** (both stores): `unobservable`, pinned by
  `check_retire_fold`: `IntoIter::fold` takes `mut self`, uses no `self` after
  `let mut guard = Retire { owner: &mut self.owner, .. }`, and ends with
  `b.iter().fold(value, consume)`.
- **V1** (`into_vec`) is mapped to `closure_into_vec_establishes_the_vec_invariant`
  (helper of VecDeque); **V2** (`try_from_std_in`) to the adopting harness
  with `observed='from_vec'`: the script checks that the Vec built at the call
  is handed only to `Ok(Self::from_vec(owner))` and pins the bodies of
  `VecDeque::from_vec` and `Vec::into_raw_parts`, which copy `len`, `cap` and
  `limit` verbatim.
- **The `from_vec` literal** is mapped to `closure_from_vec_establishes_the_invariant`
  only (helper of Vec): `from_vec` is reached with every Vec state
  (`try_from_array_in`, `clone_to`, `try_clone_in`, `try_from_std_in`).
- **W30** (`Repair::drop`) is `uncovered` (step C).

**Output** of `python3 scripts/owner_closure.py --controls`:

| Owner | Closed at `T = ()` | Sites | Dispositions | Blocking |
| --- | --- | ---: | --- | --- |
| `Buffer` | yes | 8 | 8 harness | none |
| `Vec` | **no** | 54 | 48 harness, 2 unobservable, 2 not-instantiable, 1 trust-boundary, 1 uncovered | `src/deque.rs:522` `into_vec` calls `Vec::from_raw_parts`: its harness assumes the VecDeque invariant, and VecDeque is not closed |
| `VecDeque` | **no** | 44 | 40 harness (15 of them not executed at `T = ()`), 2 unobservable, 2 uncovered | `src/deque/edit.rs:249` `Repair::drop` (no harness, step C); `src/deque.rs:509` the `from_vec` literal: its harness assumes the Vec invariant, and Vec is not closed |

The VecDeque sites with a harness: the literals of `new`, `empty` and
`clone_to`; the stores of `grow` (`head`, `cap`), `try_push_back`,
`try_push_front` (`len`; `head` dead), `pop_front` (`len`; `head` dead),
`pop_back`, `truncate`, `make_contiguous` (4, dead), `normalize` (dead),
`try_shrink_to` (`cap` and two `head`, dead), `try_insert_mut` (`len`;
`head` dead), `remove` (`len`; `head` dead), `rotate_left`, `rotate_right`
(dead), `try_append` (2), `try_split_off` (2, the fresh `result` pinned),
`drain`, `Finish::drop` (`len`; `head` dead), `clone_to`, `try_clone_from`
(3), `try_extend_copy` (2), `try_resize`. Sized capacity path:
`sized::closure_capacity_constructors_establish_the_invariant_of_every_sized_owner`
for the `empty` literal and the `cap` store of `grow`.

**Controls**, each detected (8 of 8): the four of step 9; an unmapped second
`self.len = Checked::new(at)` in `try_split_off` (the script fails); the
product table (W30 uncovered: both not closed). Two controls use a stand-in
table in which W30 alone is mapped to an unrelated VecDeque harness, where
both owners close (asserted before the controls run): a `kani::assume` added
to the into_vec harness, and one added to the from_vec harness; each leaves
both owners not closed. Unit tests (`scripts/test_verify.py`): the product
result above; the joint fixpoint on the stand-in table, and both opened again
by an `other-unit` entry for the into_vec call; the checks of a dead guard
(dropped `if`, dropped early return), of `IntoIter::fold` (a use of `self`
after the guard), of `from_vec` (a changed word) and of a Vec getter (changed
body) each fail.

**Run.** `python3 scripts/owner_closure.py --controls`: the output above,
8 of 8 controls detected. `python3 scripts/test_verify.py`: 66 OK.
`cargo fmt --all --check`: clean (no Rust file changed in this step).

**Step E is not applied.** Vec is not closed, so no Vec contract moves to
`instantiated-kani` and `scripts/premise_status.py` is unchanged (below).

### Unit 4 state after steps B to D

Checks on the tree of step D (`58fab39`), each run alone:

- `python3 scripts/verify_owner_protocol.py --mutations`: pass, 1,346 s,
  65 results, owner composition 566 verified and 0 errors,
  `source_closure_complete`, no reused prerequisite, 26 actual-Rust and 3
  staging harnesses; bindings 480 (91 state writes, 10 lends, 132 constructor
  fields, 181 unsafe callers), unchanged: deque rows are filtered there.
- `python3 scripts/verify_wrapping_memory.py --mutations`: pass, 692 s,
  9 controls detected, 53 modular calls (26 established, 27 stated), as before.
- `python3 scripts/verify.py --area deque --check miri --check miri-tree --check miri-32`:
  pass, 20 of 20 tests in each configuration.

An earlier attempt ran the two scripts above at the same time; the owner
protocol starts `verify_wrapping_memory.py` itself, the two runs collided on
the lock of `verify_source.py`, both were stopped and rerun one after the
other. Not run: `scripts/source_certificate.py`, `scripts/verify_panic_paths.py`,
`cargo test` and clippy (no product file and no non-proof Rust file changed in
unit 4).

**Step E (contract statuses) is not applied.** Vec and VecDeque are not
closed (step D), so no Vec contract becomes `instantiated-kani` and
`scripts/premise_status.py` is unchanged. No deque contract qualifies in any
case: every maintained deque `requires` adds facts of its operation
(`index < len`, `len < cap`, `raw_valid`, ...) to the ring, so none is exactly
an owner invariant. The certificate's row counts were not recomputed: the
premise table, the binding lists and Buffer's closure are the same as at
step 9 (17 `instantiated-kani`, 1,023 `premise-stated-not-proved` in that
computation). `c_keep_live` and `c_remove_live` stay stated: the design's
section 5 needs an owner decision between a stub of the two compaction
transitions and a requires-free restatement.

**What closes the unit.** One owner decision: a `cfg(kani)` getter of the
deque pointer in `src/deque.rs` (as `Compaction::valid_for` is a
`cfg(kani)` method in a product file), so that the retain loop invariant can
restate `!ptr.is_null()` (step C, verified in a disposable copy). With it, W30
has its harness and the joint closure closes VecDeque and Vec together;
step E then applies.

### Step C, completed: the retain loop contract with the approved pointer getter

Owner decision, 2026-11-28: a `cfg(kani)`-only getter of the deque pointer is
approved as a product addition (the pattern of `Compaction::valid_for`).
Done on 2026-11-28. The whole non-proof product change:

```
// src/deque.rs, after VecDeque::max_len
    #[cfg(kani)]
    fn probe_ptr(&self) -> *const T {
        self.ptr.as_ptr()
    }
// src/deque/edit.rs, on the while-let of try_retain_mut
        #[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(guard.state.valid_for(guard.owner.len()) && guard.owner.len() <= guard.owner.capacity() && guard.owner.capacity() <= guard.owner.max_len() && guard.owner.max_len() == on_entry(guard.owner.max_len()) && !guard.owner.probe_ptr().is_null()))]
```

`probe_ptr` is private (the call site `deque::edit` is a child module).

**Machine code.** The five benchmark executables (`deque`,
`jzap-throughput-analysis`, `string`, `binary_heap`, `scratch_slice` of
`tools/throughput-analysis`) built with `RUSTFLAGS="-C symbol-mangling-version=v0"`
from `git archive 660a180` and from an export of this tree, in two
directories of equal path length: 691, 834, 706, 645 and 573 function bodies,
all identical by `tools/perf-audit/codegen_diff.py` (0 differing, 0 present in
one build only) and as multisets of normalized bodies. Rebuilt in the same
directory, the five files are byte-identical.

**Harness** `deque::proofs::closure::loops::closure_retain_preserves_the_invariant`
(module under `cfg(jzap_loop_contracts)`): a `closure_deque` owner of every
length under both limit policies, a callback that keeps, removes or fails on
every call and no bound on the turns; `try_retain_mut` and `try_retain`; the
invariant and the unchanged limit asserted on every return. Verified in
29.8 s (alone) and 32.2 s (in the group); the base and step checks of the
loop contract are in the log; six covers satisfied (a strict shrink to a
nonempty length, a callback error with length above 1, `try_retain` success,
for each policy). Control `closure-deque-retain-length`
(`restored_len() + 1`) detected.

**Pins.** `scripts/deque_callers.py` (body of `try_retain_mut`),
`scripts/verify_deque.py` (`REVIEWED` hashes of `src/deque.rs` and
`src/deque/edit.rs`), `tools/panic-audit/src/main.rs`: `OWNER_INVARIANTS`
lists the predicate for `src/deque/edit.rs::try_retain_mut` as exact text;
`OWNER_GETTERS` now carries the owner type and the full attribute and
visibility text, and reviews `VecDeque::len`, `capacity`, `max_len` (without
`#[inline]`) and `probe_ptr` (`#[cfg(kani)]`, private) as whole definitions;
a unit test refuses changed bodies, a `pub` or missing `cfg(kani)` on
`probe_ptr` and an `#[inline]` on `max_len`. `scripts/source_certificate.py`:
`FOUNDATION_CONTROLS = 167`.

**`scripts/owner_closure.py`.** W30 maps to the retain harness. Controls (9
of 9 detected): the four of step 9; an unmapped deque write; a
`kani::assume` added to the retain, the into_vec or the from_vec harness
(each: neither owner closed); W30 without a harness (neither closed). The
stand-in table of step D is removed.

| Owner | Closed at `T = ()` | Dispositions | Uses the invariant of |
| --- | --- | --- | --- |
| `Buffer` | yes | 8 harness | — |
| `Vec` | **yes** | 49 harness, 2 unobservable, 2 not-instantiable, 1 trust-boundary | VecDeque (the into_vec harness) |
| `VecDeque` | **yes** | 42 harness (15 not executed at `T = ()`), 2 unobservable | Vec (the from_vec harness) |

**Run**, one at a time on this tree:

- `python3 scripts/verify_source.py --group deque-closure --mutations`: pass,
  1,142 s; 22 of 22 and 1 of 1 harnesses verified, 23 of 23 controls detected.
- `python3 scripts/verify_deque.py --kani --mutations`: pass, 663 s; 9 Kani
  harnesses, 11 compiled mutations, 48 caller controls, maintained callers
  388 verified and 0 errors.
- `cargo test --locked --offline --features std`: 462 passed, 0 failed.
  `python3 scripts/verify.py --area deque --check clippy` (both feature sets,
  `-D warnings`): pass. `cargo fmt --all --check`: clean. `cargo test` of
  `tools/panic-audit`: 6 passed.
- `python3 scripts/owner_closure.py --controls`: the table above, 9 of 9.
  `python3 scripts/test_verify.py`: 66 OK.

### Step E: Vec contracts on the jointly closed owner

Done on 2026-11-28. With Vec and VecDeque closed (step C, completed), eight
Vec contracts move to `instantiated-kani` in `scripts/premise_status.py`.
`OWNER_INVARIANT['Vec']` accepts the Vec invariant in two exact texts, the
form the maintained function uses: `owner_valid({s},size)` and its expansion
`{len}<={cap}<={limit},byte_valid({cap},size)` (`form='expanded'`).
`maintained_requires` now also reads a `requires` clause that is followed by
the body instead of `ensures` (`internal_copy_before_append` has none).
`check_instantiated` on every binding row of the owner protocol and of the
area summaries accepts all twelve contracts (each row in `src/vec*.rs` inside
`Vec<T, P, L>`).

| Contract | Maintained `requires` | Rows | Functions |
| --- | --- | ---: | --- |
| `checked_owner_length` | `owner_valid(s,size)` | 1 | `try_set_len` |
| `split_owner` | `owner_valid(original,size)` | 3 | `try_split_off` |
| `shortened_owner` | `owner_valid(s,size)` | 4 | `pop`, `truncate` |
| `owner_to_array` | `owner_valid(s,size)` | 2 | `try_into_array` |
| `memory_reserve` | `len<=cap<=limit,byte_valid(cap,size)` | 2 | `grow`, `reserve_length` |
| `insertion_before_moves` | the same | 2 | `try_insert` |
| `internal_copy_before_append` | the same | 2 | `try_extend_copy_from_within` |
| `drain_constructor` | the same | 5 | `try_drain` |

Instantiations recorded with the rows: `T = ()` for every Vec method and lend
(`Unmetered`, one exchange fixture with `Budget::Limited`), jointly with
VecDeque; `[(); 1]` and `[(); N]` for the bitwise extension and
`try_into_flattened`; `u8`, `u64`, `[u64; 200]` and a 64-aligned type for
the capacity paths with the storage functions stubbed. The byte bound of the
maintained `requires` is vacuous at `T = ()` and asserted by the sized
capacity harnesses only.

Considered and left stated: `commit_reserved_owner` (a row in
`src/clone.rs`, outside `Vec<T, P, L>`); `append_owner`, `exchanged_owners`
(two owner invariants; `check_instantiated` compares one);
`raw_parts_owner` (its rows are the literal of the public unsafe
`Vec::from_raw_parts`, whose premise for external callers is the
public-unsafe contract, not the closure); `clone_within_operation`,
`owned_resize_operation` (`len<=cap<=limit` without the byte bound: not the
exact text); `initialized_operation`, `complete_splice` (the invariant plus
`call_requires`; not moved without an owner decision);
`reservation_before_bulk_write` (Buffer rows), `extend_operation` and
`vectored_owner` (`Vec<u8>` rows), `resized_owner` and `adopted_owner`
(further conjuncts); every deque contract (each adds operation facts to
`ring`). `c_keep_live` and `c_remove_live` stay stated (design section 5,
owner decision).

**Control.** A unit test (`scripts/test_verify.py`) makes the expanded
`requires` of `memory_reserve` weaker (`len <= cap, byte_valid(cap, size)`)
and stronger (an added `len > 0`): `check_instantiated` refuses both and
accepts the original; a `drain_constructor` row in `src/clone.rs` or in
`Vec<u8, ..>` is refused; each Vec contract fails when Vec is not closed.

**Row counts**, computed as in step 9 (`counts.py`, local copy
`target/verification/i16/unit4/e/counts.py`; before with `premise_status.py`
of `660a180` and Buffer's closure, after with this tree and the joint
closure; owner rows from the fresh owner-protocol run below; area rows from
the area summaries on disk: the deque summary from the step C run, the others
from bindings-only runs of 2026-11-27):

| Disposition | Before | After |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | 17 | 38 |
| trust-boundary | 0 | 0 |
| premise-stated-not-proved | 1,038 | 1,017 |
| unproved | 21 | 21 |
| total | 1,181 | 1,181 |

The 21 moved rows are exactly the rows of the eight contracts above. Against
step 9 (1,023 stated, 36 unproved) the before column differs by 15 rows that
moved from `unproved` to stated: the deque summary on disk now lists its nine
Kani harnesses as verified (the bindings-only artifact noted in step 9). The
certificate itself was not run.

**Run.**

- `python3 scripts/verify_owner_protocol.py --mutations` on the tree of
  step C plus this change: pass, 1,395 s, 65 results, owner composition 566
  verified and 0 errors, `source_closure_complete`, no reused prerequisite;
  bindings 480 (91, 10, 132, 181), unchanged.
- `python3 scripts/test_verify.py`: 66 OK. `cargo fmt --all --check`: clean.

Not run: `scripts/source_certificate.py`, `scripts/verify_panic_paths.py`,
`scripts/verify_wrapping_memory.py` and Miri after steps C and E (run on
`58fab39`; step C changed only `cfg(kani)` code, and the machine code of the
five executables is identical).

## Unit 7: BinaryHeap

Done on 2026-11-28. No product file changed: `git diff e16d0c6 -- src
':!src/**/*proofs.rs'` is empty. No contract changed status. The design report
(`target/verification/i16/designs/unit-7-no-product-change.md`, local) was
written from reading the source and the scanner inventory; the runs are below.

### The 13 contracts and their premises

The 13 are the maintained callers of `tools/memory-proof/binary-heap.verus.rs`
(`heap_element_caller`, `heap_move_caller`, `heap_restore_caller`,
`heap_peek_caller`, `heap_sift_up_caller`, `heap_descend_caller`,
`heap_sift_bottom_caller`, `heap_rebuild_caller`, `heap_rebuild_tail_caller`,
`heap_pop_caller`, `heap_peek_drop_caller`, `heap_push_caller`,
`heap_sorted_caller`), bound by `scripts/verify_binary_heap.py` to 43 of the
50 unsafe-block rows of the four heap files. Their `requires` are over a
`RawStorage` `s`, not over an owner:

| Premise | Where it comes from in the product |
| --- | --- |
| `raw_valid(s)` | the Vec storage is a valid allocation of `cap` elements: the allocator (trust boundary) and the pairing of `ptr` with `cap`, which no closure invariant states (`ptr` is not an invariant word) |
| `end <= s.cap` | the slice lies in the storage: for `Vec::as_mut_slice`, the Vec invariant `len <= cap`; for the `core.rs` kernels, which take any `&mut [T]`, the validity of a safe slice |
| `pos < end`, `index != pos`, `len > 0` | local facts of the product caller (`pop` tests `is_empty`, `try_push` sifts after a successful push, the geometry kernels in the sift loops); connected by whole-body text (`heap_callers.BODIES`), not by a solver |
| `!zst ==> end <= isize::MAX` | the slice layout of a sized element |
| `0 < len <= s.cap` at `PeekMut::drop` and `PeekMut::pop` | the guard's `original_len`: `core::set_len` discards the result of `Vec::try_set_len`, so the length is restored only if `original_len <= capacity` holds there |
| lengths of `replies`, `choices`, `stops` | oracles of the model for comparison results; no product counterpart |

**Heap order is not a premise of any of the 13.** Every comparison in the model
is an arbitrary oracle bit, so the memory facts hold for every result of `Ord`.
The comment "Prefix [start,pos) has heap order" on `sift_up` is a functional
precondition, not a memory premise. There is no separate question to report.

### BinaryHeap is a wrapper of one Vec word

`BinaryHeap<T, P, L>` has one private field, `data: Vec<T, P, L>`. The Vec words
are private to `vec` (`check_privacy`), so heap code changes them only through
Vec methods, which are Vec sites of the Vec closure. The scanner inventory of
the four non-proof heap files has these sites of the field:

| Kind | Function | Expression | Disposition |
| --- | --- | --- | --- |
| literal | `new`, `try_with_capacity`, `new_in`, `try_with_capacity_in`, `from_vec`, `try_clone` | `Self { data }` | harness (constructors; `from_vec` at N = 3 through `try_from_array`) |
| lend | `pop` | `&mut self.data` (to `core::pop_nonempty`) | harness (push and pop) |
| lend | `PeekMut::deref_mut`, `PeekMut::drop`, `PeekMut::pop` (2) | `&mut self.heap.data`, `&mut this.heap.data` (to `core::set_len`, `core::pop_nonempty`) | harness (peek_mut) |
| lend | `Drain::new` | `&mut heap.data` (to `core::set_len`) | harness (drain) |
| lend | `try_append` (2) | `&mut other.data` to `Vec::try_reuse_larger_buffer` and `Vec::try_append` | inner-closure: a Vec method |
| swap | `try_append` (2) | `mem::swap(self, other)` of two `&mut Self` | inner-closure: two whole values exchanged |
| write of `data`, pattern binding of `data` | none | | the script fails on one |

`scripts/owner_closure.py` has a new table `WRAPPERS` and the check
`wrapper_sites`: the struct is exactly `data: Vec<T, P, L>` and private, the
four heap files are the module's only non-proof files and include no other
file, the bodies of `core::set_len` (`let _ = unsafe { data.try_set_len(len) };`)
and `core::pop_nonempty` (only `len`, `as_ptr`, `as_mut_ptr`, `as_mut_slice`
and `set_len` on the Vec) are pinned, the five element kernels take
`&mut [T]` (pinned signatures), and every literal, lend of the field and
`mem::swap`/`replace`/`take` in the heap files has an entry and every entry a
site. A harness counts only if it is admissible (the rules of step 9; `BinaryHeap`
literals are now also refused outside a helper) and every owner whose helper it
uses is closed; an `inner-closure` entry names a text that occurs once in the
function and hands the field to a Vec method or exchanges whole values. The
wrapper is closed exactly when its inner owner is closed and no site is
uncovered. It is not an owner of its own words in the joint fixpoint.

Auto-reference method calls on the field (`self.data.try_push(value)` and the
other delegations) are a scanner channel that step 3 lists as not recorded;
they are Vec methods by type. The raw writes of the heap files go to element
pointers or the Hole's stack value; the files are pinned by sha256
(`verify_binary_heap.REVIEWED`).

### Harnesses

`src/collections/binary_heap/closure_proofs.rs` (included by
`#[path] mod closure;` in `src/collections/binary_heap/proofs.rs`). The helper
`closure_heap` builds `BinaryHeap { data }` from a Vec of `()` made by
`Vec::from_raw_parts` with arbitrary length and capacity words and assumes only
the Vec invariant through the pinned getters (as `closure_vec_owner` of unit 4;
its owner is Vec). Every length is a heap of `()`.

| Harness (`collections::binary_heap::proofs::closure::`) | Runs | Asserts | Solver time |
| --- | --- | --- | ---: |
| `closure_constructors_establish_the_invariant` | `new`, `new_in`, `Default`, `TryDefault`, `try_with_capacity(_in)` for any request, `try_from_array(_in)` at N = 3, `try_clone` and `into_vec` of an arbitrary heap | Vec invariant; capacity at least the request; clone length equal | 2.0 s |
| `closure_push_pop_preserve_the_invariant` | `try_push`, `pop` under `LengthLimit` (any word) and `Unlimited`, `kani::unwind(70)` | invariant and limit; `Ok` gives `len + 1`, refusal unchanged; `pop` is `None` iff empty, else `len - 1` | 92.4 s |
| `closure_peek_mut_restores_the_length` | `peek_mut`, optionally `deref_mut`, then drop, `PeekMut::pop` or `mem::forget`, both policies, `kani::unwind(70)` | after `deref_mut`: `original_len == len`, heap length 1, `original_len <= capacity` unchanged (the PeekMut premise above); drop restores `len`; pop gives `len - 1`; forget after mutation leaves the root only | 102.9 s |
| `closure_drain_retires_the_length` | `drain`, optionally `next` and `next_back`, then drop or forget, both policies | the drain length is the old length less the values taken; heap empty and capacity unchanged afterwards | 1.2 s |

The unwinding assertions of the descent loop of `sift_bottom` (at most 64
iterations at `T = ()`) succeed at bound 70. Covers satisfied: a refused push,
a push on a nonempty heap, a pop of more than two, a mutated peek over more than
two (drop and pop), a nonempty clone, a drain of more than two.

Not harnessed: `try_append`, `try_retain`, `try_extend`, `into_sorted_vec` and
`from_vec` at an arbitrary length. Each runs `rebuild` or `rebuild_tail`, a loop
over the length with no bound at `T = ()`; a loop invariant there would be a
product attribute and is not needed for the Vec invariant, because these loops
take `&mut [T]` and write no Vec word. The Vec writes of these functions are
Vec methods with Vec closure harnesses, and their whole-value swaps are the
`inner-closure` entries above.

**Registration.** `scripts/verify_source.py`: group `heap-closure` (loop
contracts on, as every group; four harnesses) and six controls, each a mutation
of one heap product statement in a disposable copy that must end in a solver
counterexample of the named harness:

| Control | Mutation | Harness |
| --- | --- | --- |
| `closure-heap-clone-length` | `try_clone` clears the copied Vec | constructors |
| `closure-heap-pop-length` | `pop_nonempty` sets the length to `last + 2` | push and pop |
| `closure-heap-peek-hidden-length` | `deref_mut` hides the tail behind length 2 | peek_mut |
| `closure-heap-peek-restore-length` | `PeekMut::drop` restores `len - 1` | peek_mut |
| `closure-heap-peek-pop-restore` | `PeekMut::pop` restores length 1 | peek_mut |
| `closure-heap-drain-length` | `Drain::new` sets the length to 1 | drain |

`scripts/source_certificate.py`: `heap-closure` is in `FOUNDATION_GROUPS`,
`FOUNDATION_CONTROLS = 173`. `scripts/verify.py`: `heap-closure` is in the
direct-source plans of `binary-heap`, `foundation` and `all`; the heap area's
Kani job and `scripts/verify_binary_heap.py` select the six model harnesses by
exact name (`HEAP_MODEL_HARNESSES`), so the closure harnesses do not change
their selection or count.

### Closure check

Output of `python3 scripts/owner_closure.py --controls`:

| Owner | Closed at `T = ()` | Dispositions | Uses the invariant of |
| --- | --- | --- | --- |
| `Buffer` | yes | 8 harness | — |
| `Vec` | yes | 49 harness, 2 unobservable, 2 not-instantiable, 1 trust-boundary | VecDeque |
| `VecDeque` | yes | 42 harness (15 not executed at `T = ()`), 2 unobservable | Vec |
| `BinaryHeap` (wrapper of Vec) | yes | 12 harness, 4 inner-closure | Vec |

Controls, 15 of 15 detected: the nine of units 1 and 4 and six new ones. With
the retain store of VecDeque uncovered (Vec not closed), BinaryHeap is not
closed; a `kani::assume` added to the peek harness leaves BinaryHeap not closed
and Vec closed; a new lend `(&mut self.data).clear()`, a second struct field, a
write `self.data = ..` and a changed `core::set_len` body each fail the script.

### Status moves: none

`check_instantiated` accepts a contract only if its maintained `requires` is
exactly an owner invariant text and every row is in a function of that owner
generic in its element. No heap contract qualifies on either count: each
`requires` adds `raw_valid(s)`, the slice bound and local index facts (and the
model's oracle lengths) to anything an owner invariant states, and every row
is in `BinaryHeap<..>`, `PeekMut<..>`, `Hole<..>`, `Drain<..>` or a free kernel
of the heap files. `trust-boundary` does not apply either: no contract rests on
exactly one item of the fixed list. `scripts/premise_status.py` records this in
the reason of the heap entry; no status changed. A unit test
(`test_heap_contracts_are_not_accepted_as_instantiated`) keeps each of the 13
stated with BinaryHeap closed, and registers each under Vec in both accepted
forms: `check_instantiated` refuses all 26 registrations, and refuses a heap row
bound to an accepted Vec contract.

What would move them is an owner decision, not taken here: a restatement of the
heap callers over the Vec owner state with a rule that admits local facts
discharged by a pinned guard (`is_empty` before `pop`, a successful push before
`sift_up`), and a basis for `raw_valid` of Vec storage.

### Run

One at a time on this tree (Kani 0.68.0, CBMC 6.11.0, CaDiCaL, `--object-bits 10`
for the group, 12 for the heap model harnesses):

- Each new harness alone first (`cargo kani --lib --exact`, loop contracts on):
  constructors 1.9 s and drain 1.2 s (71 s with the build), push and pop
  93.9 s (101 s), peek_mut 106.5 s (113 s); all verified.
- `python3 scripts/verify_source.py --group heap-closure --mutations`: pass,
  782 s; 4 of 4 harnesses verified, 6 of 6 controls detected.
- `python3 scripts/verify_binary_heap.py --kani --mutations`: pass, 1,180 s,
  `complete=True`; 6 of 6 model harnesses by exact name, maintained callers 372
  verified and 0 errors, 24 caller controls and 9 compiled controls detected,
  50 bindings.
- `python3 scripts/owner_closure.py --controls`: the table above, 15 of 15.
- `python3 scripts/test_verify.py`: 68 OK. `cargo fmt --all --check`: clean.

- `python3 scripts/verify_owner_protocol.py --mutations`: pass, 1,397 s,
  65 results, owner composition 566 verified and 0 errors,
  `source_closure_complete`, no reused prerequisite; bindings 480 (91 state
  writes, 10 lends, 132 constructor fields, 181 unsafe callers), unchanged
  (`unbound_field_borrows` binary-heap 9, as before: the 8 lends of `data`
  above and `&mut guard.start`).

Not run: `scripts/source_certificate.py`, `scripts/verify_panic_paths.py`,
`scripts/verify_wrapping_memory.py`, Miri, `cargo test` and clippy (no
non-proof Rust file changed). No machine-code comparison was made: no product
file changed.

**Row counts**, computed as in unit 4 step E (`counts.py`, local copy
`target/verification/i16/unit7/counts/counts.py`; before with
`premise_status.py` of `e16d0c6`, after with this tree, both with the current
closure; owner rows from the owner-protocol run above, heap rows from the
`verify_binary_heap.py` run above, the other areas from the summaries on disk):

| Disposition | Before | After |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | 38 | 38 |
| trust-boundary | 0 | 0 |
| premise-stated-not-proved | 1,020 | 1,020 |
| unproved | 18 | 18 |
| total | 1,181 | 1,181 |

No row changed disposition. All 50 heap rows are `premise-stated-not-proved`.
Against step E of unit 4 (1,017 stated, 21 unproved), three rows moved from
`unproved` to stated in both columns: the heap summary on disk now lists the
six model harnesses as verified, so the three rows bound to
`kani:collections::binary_heap::proofs::actual_owner_pop_peek_and_drain_protocols`
(a stated bounded scenario) are no longer counted as unproved (the
bindings-only artifact noted in step 9). The certificate itself was not run.

### Rules A and B applied (approved by the owner on 2026-11-28)

The owner approved two rule changes on 2026-11-28 ("승인"); their text is in
the "Rule" section above ("Extended acceptance and storage validity"). This
step implements both and applies them to the 13 heap contracts.

**Rule B in the closure.** The pointer/capacity pairing is part of the Vec and
VecDeque closure invariants (Buffer is not changed: no Vec or heap contract
uses its storage).

| Where | What is asserted | Instantiation |
| --- | --- | --- |
| `vec::query_proofs::closure_invariant` | `size_of::<T>() != 0 && cap != 0 || as_ptr().addr() == align_of::<T>()` | every Vec closure harness (`T = ()`): the pointer of every reachable owner is the dangling pointer |
| `deque::proofs::closure::closure_invariant` | the same through `probe_ptr` | every VecDeque closure harness (`T = ()`) |
| `into_vec` harness, heap `closure_exit` | `as_ptr().addr() == align_of::<()>()` | `T = ()` |
| `vec::growth_proofs::sized`, `deque::proofs::closure::sized` | the stubs allocate fresh distinct aligned addresses and record the one live allocation `(address, layout)`; `reallocate` and `deallocate` assert that they are given exactly that allocation; every exit asserts `cap == 0` (empty layout) gives the dangling pointer and otherwise the pointer and `layout::array::<T>(cap)` are the recorded allocation | `u8`, `u64`, `[u64; 200]`, a 64-aligned type, storage stubbed |

What this proves: at `T = ()`, the owner's pointer is always the dangling
pointer; on the sized capacity paths, the stored pointer is the one the
(stubbed) allocator returned for exactly `layout::array::<T>(cap)`, and every
reallocation and deallocation is handed that allocation. It does not prove
anything about the real allocator beyond trust item (1), nor about sized
paths other than the capacity paths.

Two product loop invariants (approved `cfg(kani)` attributes) havoc the owner
pointer, so they now restate the pairing at a zero-sized element:

```
// src/vec.rs, Vec::try_extend_fallible, appended to the existing invariant
&& (core::mem::size_of::<T>() != 0 || guard.owner.as_ptr().addr() == core::mem::align_of::<T>())
// src/deque/edit.rs, VecDeque::try_retain_mut, appended likewise
&& (core::mem::size_of::<T>() != 0 || guard.owner.probe_ptr().addr() == core::mem::align_of::<T>())
```

Without them the two loop harnesses fail on the new exit assertion (run).
An equality with `on_entry(...)` of the pointer was tried first and fails
inside Kani's contract instrumentation (write-set insertion failures), with a
pointer comparison and with `.addr()`; casts are not accepted by the
attribute parser. `tools/panic-audit` (`OWNER_INVARIANTS`),
`scripts/deque_callers.py` and the `verify_deque.py` review hash pin the new
texts; `as_ptr` and `probe_ptr` were already reviewed getters.

Machine code: the five benchmark executables (`deque`,
`jzap-throughput-analysis`, `string`, `binary_heap`, `scratch_slice`) built
with `RUSTFLAGS="-C symbol-mangling-version=v0"` from `git archive d83baab`
and from this tree, in `/home/user/cgA/w` and `/home/user/cgB/w`: 691, 834,
706, 645 and 573 function bodies, 0 differing and none present in one build
only (`tools/perf-audit/codegen_diff.py`); rebuilt in the same directory after
`cargo clean`, all five are byte-identical.

**Rule B in the model.** `tools/memory-proof/binary-heap.verus.rs` defines
`from_allocation(s)` (the documented result of a successful allocation:
non-null, aligned, no address wrap; the trust item, as a definition rather
than an axiom), `paired_storage(s, cap, size)` (`s.cap == cap`, `s.size ==
size`, the compiler's alignment facts, and the dangling pointer at `cap == 0`
or `size == 0`, else `from_allocation(s)`) and the lemma `paired_raw`, proved:
`paired_storage` and `byte_valid(cap, size)` give `raw_valid(s)` and
`size == 0 || cap <= isize::MAX`. The composition runs with `--no-cheating`,
which refuses `external_body` and `uninterp`; the first draft used both and
was refused, so the item is a definition.

**Rule A for the heap.** The heap model is restated, with no product change:

- The comparison oracles have no precondition: `pick(o, i)` reads an
  arbitrary sequence (false past its end), so the `replies@.len() >= end`
  conjuncts are gone; every comparison sequence is still one choice.
- The callers the product enters with a Vec require the expanded Vec
  invariant over the words of that Vec at the modeled point, `paired_storage`,
  and their local facts only: `heap_push_caller` (`len > 0`),
  `heap_pop_caller` (`len > 0`), `heap_peek_drop_caller` (`0 < len`,
  `len <= vlen`), `heap_sorted_caller` (none). Four new maintained callers,
  without rows, model the other product entries of the kernels:
  `heap_from_vec_caller`, `heap_append_caller`, `heap_retain_repair_caller`,
  `heap_extend_repair_caller`; their whole product bodies are pinned in
  `scripts/heap_callers.py`.
- `heap_rebuild_tail_caller` models both branches (the cost estimate that
  picks one is an arbitrary choice: it never bounds memory).
- Three rows that only call `core::set_len` (in `PeekMut::deref_mut`,
  `PeekMut::drop` and `PeekMut::pop`) were bound by function name to
  `heap_peek_caller`, `heap_peek_drop_caller` and `heap_pop_caller`, whose
  models do not contain that call. They are now bound to the set_len protocol
  harness (`actual_owner_pop_peek_and_drain_protocols`, stated), like the
  other `set_len` sites.

`scripts/local_acceptance.py` implements the rule and
`premise_status.check_instantiated` calls it; `premise_status` has the
disposition `instantiated-kani+local`, counted separately by
`source_certificate.py`. The discharges:

| Contract | Rows | Discharge |
| --- | ---: | --- |
| `heap_push_caller` | 1 | Kani: `closure_push_establishes_its_local_fact` runs `try_push` with `core::sift_up` replaced by a stub asserting `data.len() > 0` |
| `heap_pop_caller` | 7 | Kani: `closure_pop_establishes_its_local_fact` runs `BinaryHeap::pop` and `PeekMut::pop` with `core::pop_nonempty` replaced by a stub asserting `data.len() > 0` |
| `heap_peek_drop_caller` | 1 | Kani: `closure_peek_drop_establishes_its_local_facts` runs `PeekMut::drop` (after an optional `deref_mut`) with `core::sift_down` replaced by a stub asserting `0 < end && end <= data.len()` |
| `heap_sorted_caller` | 2 | none needed: (i) and (ii) only |
| `heap_sift_up_caller` | 4 | verified callers: `try_push` (`heap_push_caller`), `rebuild_tail` (`heap_rebuild_tail_caller`) |
| `heap_descend_caller` | 7 | verified callers: `PeekMut::drop`, `into_sorted_vec`, `rebuild` |
| `heap_sift_bottom_caller` | 7 | verified caller: `pop_nonempty` |
| `heap_rebuild_caller` | 1 | verified callers: `from_vec` (`heap_from_vec_caller`), `rebuild_tail` |
| `heap_rebuild_tail_caller` | 1 | verified callers: `try_append`, the two `Repair::drop` |
| `heap_element_caller` | 4 | verified callers of `Hole::new` and `Hole::get`: `sift_up`, `sift_down`, `sift_bottom` |
| `heap_move_caller` | 2 | verified callers of `Hole::move_to`: the same |

The product call table (callee to calling function and count) is pinned and
compared with the files; it is valid only for their reviewed sha256
(`verify_binary_heap.REVIEWED`), which `check` also compares. Each Kani
discharge is checked for: its group (`heap-closure`, an `EXTRA` invocation
with `-Z stubbing`), admissibility by `owner_closure.admissible` (owner from
`closure_heap`, no other assumption), the `#[kani::stub(..)]` attribute of
the row's callee, the stub body as pinned text, and a call of the product
function in the harness.

Left stated: `heap_restore_caller` (`Hole::drop` runs as drop glue; there is
no product call to a verified caller and no callee to stub) and
`heap_peek_caller` (its rows are in `Deref::deref` and `DerefMut::deref_mut`,
entered from user code; `0 < len` is the PeekMut guard invariant, which the
rule's two discharge forms do not cover).

**Units 1 and 4.** No contract qualifies without a restatement, so none moved.
A mechanical survey of every stated contract whose maintained `requires`
contains an owner-invariant conjunct (local, `target/verification/i16/unit7b/survey.txt`):

| Group | Contracts | Why not |
| --- | --- | --- |
| VecDeque callers | every `deque_*_caller` | `raw_valid(s)`, not the rule B storage text; their local facts (`len < cap`, `index < len`, `len > 0`, ...) are at unsafe blocks inside the product function itself, with no product callee to stub and no verified maintained caller of the calling function |
| Vec with callback premises | `initialized_operation`, `complete_splice`, `extend_operation`, `buffer_span`, `splice_fill_loop`, `retained_loop`, `dedup_loop`, `extract_next_loop`, `prefix_storage_connection` | `call_requires` of user callbacks: a trust-boundary premise, not a local fact of rule A |
| Vec, inexact owner text | `clone_within_operation`, `owned_resize_operation`, `reservation_before_bulk_write`, `cursor_before_read`, `boxed_to_owner`, `resized_owner`, `checked_index_before_access`, `removal_before_moves`, `spare_view_before_slice`, `swap_remove_before_moves` | `len<=cap<=limit` without the byte bound, or `len<=cap` alone: not an accepted form of (i), and no discharge exists for the rest |
| Two owners | `append_owner`, `exchanged_owners` | two owner invariants; the rule's (i) is one |
| Guard states | `compaction_before_move`, `compaction_before_element`, `extraction_before_move`, `drain_before_tail_restore` | guard pair invariants, not local facts with a discharge |
| Others | `commit_reserved_owner` (row in `src/clone.rs`), `raw_parts_owner` (public unsafe literal), `owner_remaining_limit`, `string_*`, `retain_*`, `concurrent_commit_preserves_tokens` | outside a Vec function, trust boundary, or another unit |

**Run**, one at a time on this tree (Kani 0.68.0, CBMC 6.11.0, CaDiCaL):

- Alone first: the changed loop harnesses (`closure_extend_fallible_...`,
  `closure_iterator_entry_points_...`, deque `closure_retain_...`) failed on
  the pairing assertion before the loop invariants were extended, and verify
  after; the three precondition-stub harnesses verify (2.8 s, 1.0 s, 1.2 s),
  their stub assertions are reached (status SUCCESS, not unreachable).
- `python3 scripts/owner_closure.py --controls`: pass, 54 s; Buffer, Vec,
  VecDeque and BinaryHeap closed; 15 of 15 controls detected.
- `python3 scripts/verify_source.py --group G --mutations`, each pass:
  `heap-closure` 698 s (4 + 3 stubbed harnesses, 9 of 9 controls; a first run
  was invalidated by an edit of `verify_source.py` during it and was rerun),
  `deque-closure` 1,222 s (24 controls), `owner-metadata` 1,890 s (37),
  `vec-layout-growth` 2,415 s (19), `vec-compaction` 260 s (3),
  `vec-splice-fill` 1,218 s (15), `vec-extraction` 82 s (2), `clone` 1,353 s
  (8), `vec-element-loops` 1,748 s (6). Three new controls break the pairing
  and are detected: the `empty` literal of Vec with a non-dangling pointer
  (owner-metadata), and the pointer store of Vec `grow` and of VecDeque `grow`
  removed (the sized harnesses).
- `python3 scripts/verify_binary_heap.py --kani --mutations`: pass, 1,049 s,
  `complete=True`; maintained callers 380 verified and 0 errors; 6 model
  harnesses; 21 solver controls and 11 text controls (5 and 3 new), 9
  compiled controls; 50 bindings.
- `python3 scripts/verify_deque.py --kani --mutations`: pass, 629 s.
- `python3 scripts/verify_owner_protocol.py --mutations`: pass, 1,343 s,
  65 results, 566 verified and 0 errors, `source_closure_complete`, no reused
  prerequisite; bindings 480 unchanged.
- `cargo test --locked --offline --features std`: 462 passed, 0 failed.
  Clippy (`verify.py --check clippy`) for the areas `vec`, `deque` and
  `binary-heap`: pass. `cargo test` of `tools/panic-audit`: 6 passed.
- `python3 scripts/test_verify.py`: 69 OK (the new rule-A controls: an extra
  conjunct in an entry caller, a caller missing from the verified set, a
  discharge harness out of its group, a weakened stub, a removed stub
  attribute, a harness that no longer runs the product function, an added
  assumption, a caller that no longer reaches the contract, an owner or the
  wrapper not closed, rows outside the pinned functions including the
  `PeekMut::pop` `set_len` block, and a new product call of a kernel).
- `cargo fmt --all --check`: clean.

Not run: `scripts/source_certificate.py`, `scripts/verify_panic_paths.py`,
`scripts/verify_wrapping_memory.py`, Miri, the `buffer` and `layout` groups
(their proof files did not change).

**Row counts** (`counts.py`, local copy
`target/verification/i16/unit7b/counts/counts.py`; before with
`premise_status.py` of `171503b`, after with this tree; both on the bindings
of the runs above, in which three `set_len` rows are rebound):

| Disposition | Before | After |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | 38 | 38 |
| instantiated-kani+local | — | 37 |
| trust-boundary | 0 | 0 |
| premise-stated-not-proved | 1,020 | 983 |
| unproved | 18 | 18 |
| total | 1,181 | 1,181 |

The 37 moved rows are exactly the rows of the 11 heap contracts; the heap
files have 37 `instantiated-kani+local` and 13 stated rows. The certificate
itself was not run.

## Unit 8: Scratch

Stopped on 2026-11-29 at the first stop condition met ("a closure that does
not close"). No product file changed: `git diff 8d4b2be -- src` is empty, and
no script, binding or status changed. The design report
(`target/verification/i16/designs/unit-8-no-product-change.md`, local) was
written from reading the source and the scanner inventory; the runs are below.

### The 7 contracts

Maintained callers of `tools/memory-proof/scratch.verus.rs`, bound by
`scripts/scratch_callers.py` `SITES` to 18 unsafe-site and state rows of
`src/scratch.rs` and `src/scratch/owned.rs` (the scratch summary on disk, whose
source hashes equal `verify_scratch_slice.REVIEWED` and this tree).

| Contract | `requires` | Rows |
| --- | --- | ---: |
| `scratch_prefix_caller` | `raw_valid(s), len<=s.cap` | 2 (`Scratch::as_slice`, `as_mut_slice`) |
| `scratch_push_caller` | `raw_valid(s), s.cap==cap, len<=cap` | 1 (`Scratch::try_push`) |
| `scratch_pop_caller` | `raw_valid(s), s.cap==cap, 0<len, len<=cap` | 2 (`Scratch::pop`) |
| `scratch_truncate_caller` | `raw_valid(s), s.cap==cap, old<=cap` | 2 (`Scratch::truncate`) |
| `scratch_copy_caller` | `raw_valid(s), s.cap==cap, len<=cap`, `raw_valid(source)`, `source.cap==count`, equal size and align, `source` and `s` disjoint | 6 (`Scratch::copy_admitted` 3, `try_extend_copy`; `ScratchBuf::copy_admitted` 2) |
| `scratch_cloned_caller` | `start<=cap` | 2 (`Scratch::try_extend_cloned`, `ScratchBuf::try_extend_cloned`) |
| `scratch_resize_init_caller` | `raw_valid(s), s.cap==cap, len<=cap` | 3 (`Scratch::try_resize_with_init`) |

### Two owners, checked from the source and the scanner inventory

| Owner | Kind | Words | Sites |
| --- | --- | --- | --- |
| `Scratch<'a, T>` (`src/scratch.rs`) | a distinct owner: `storage: &'a mut [MaybeUninit<T>]`, `len: Checked<usize>`, both private; no Vec | numeric invariant `len <= storage.len()` | 1 literal (`new`; `from_bytes` calls it), 6 writes of `len` (`try_push`, `pop`, `truncate`, `copy_admitted`, the loop of `try_resize_with_init`, `try_resize`), no borrow, pattern binding or swap of a word; `Rollback` lends the whole owner and its drop calls `truncate`. `storage` is written only by the literal. `scratch::owned` can name the private fields and does not |
| `ScratchBuf<T, P, L>` (`src/scratch/owned.rs`) | a wrapper of one Vec word: `values: Vec<T, P, L>`, private, visible only in `scratch::owned` | the Vec invariant of the field | 6 literals (`new`, `try_with_capacity_in`, `try_with_capacity_and_limit_in`, `from_vec`, `try_clone`, `try_clone_in`); no write, lend, pattern binding or swap of `values`; the Vec words change only through Vec methods (auto-reference calls) |

### Which contracts could move under the approved bases

`raw_valid(s)` for `Scratch` is the validity of the caller's safe slice in the
field `storage` (for `from_bytes`, a cast of a safe `&mut [u8]` to
`MaybeUninit<u8>`, which has the same layout): exactly the trust item
"compiler/core: the validity of safe references and slices". Rule B does not
apply to it: there is no allocation to pair.

| Contract | Under the approved rules | Reason |
| --- | --- | --- |
| `scratch_cloned_caller` | could move after a per-owner split: the `Scratch` row to `instantiated-kani` (`start<=cap` is exactly `{len}<={cap}`), the `ScratchBuf` row to rule A as a new caller requiring the expanded Vec invariant only | needs `Scratch` closed (not achieved, below) and `ScratchBuf` closed as a wrapper |
| `scratch_prefix_caller`, `scratch_push_caller`, `scratch_truncate_caller`, `scratch_resize_init_caller` | stay stated | the owner invariant plus `raw_valid(s)` of a borrowed slice, a trust-boundary conjunct; no approved rule accepts an owner invariant together with a trust item (`trust-boundary` needs the whole premise to be one item, `instantiated-kani` the invariant alone, rule A (ii) only the allocation pairing) |
| `scratch_pop_caller` | stays stated | as above, plus the local fact `0<len`, established by the `is_empty` guard inside `pop`; rule A discharges by a verified caller or a precondition stub of a product callee at the row, and the callees at the rows are `core` functions |
| `scratch_copy_caller` | stays stated | as above for the storage; the source premises are the safe `&[T]` argument and its disjointness from the `&mut` storage: the same trust item, not a local fact |

### Run: the Scratch closure harnesses and the loop contract

Harnesses at `T = ()`, written in `src/scratch/closure_proofs.rs` (included by
`src/scratch/proofs.rs`) and run alone with
`RUSTFLAGS="--cfg jzap_loop_contracts" cargo kani --lib --exact --solver cadical -Z loop-contracts --harness .. -Z unstable-options --cbmc-args --object-bits 10`
(Kani 0.68.0, CBMC 6.11.0). The helper `closure_scratch` builds an owner over a
dangling `&mut [MaybeUninit<()>]` of any length and any length word and assumes
only `len <= storage.len()`; each harness asserts the invariant and the
unchanged storage (length and address) on every return.

| Harness | Site | Result | Solver time |
| --- | --- | --- | ---: |
| `closure_constructor_establishes_the_invariant` | the `new` literal, every storage length | verified | 0.05 s |
| `closure_push_preserves_the_invariant` | `try_push` | verified | 0.40 s |
| `closure_pop_preserves_the_invariant` | `pop` | verified | 0.15 s |
| `closure_truncate_preserves_the_invariant` | `truncate`, `clear` | verified | 0.17 s |
| `closure_extend_copy_preserves_the_invariant` | `copy_admitted` through `try_extend_copy` and `try_extend_cloned`, a source of every length | verified | 1.6 s |
| `closure_resize_preserves_the_invariant` | `try_resize` (zero-sized copy path) | verified | 0.32 s |
| `loops::closure_resize_with_init_preserves_the_invariant` | the loop store of `try_resize_with_init`, under the loop contract | **failed** | 5.6 s |
| `loops::closure_resize_callers_preserve_the_invariant` | the same loop through `try_resize` and `try_extend_cloned` of a zero-sized type without a copy witness | **failed** | 13.8 s |

The loop store needs the loop to run without a bound, so the approved
`cfg(kani)` attribute was added to the product loop in the working tree:

```
#[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(original <= guard.owner.len() && guard.owner.len() <= new_len))]
```

(the form of `Vec::try_resize_with_init`). Results of the loop harness:

| Variant | Result |
| --- | --- |
| the attribute above | `__CPROVER_contracts_car_set_insert` fails ("ptr NULL or writable up to size", "CAR size is less than __CPROVER_max_malloc_size"); the exit assertions on the storage and the invariant fail (the inferred write set covers the slice length) |
| with `&& guard.owner.capacity() == on_entry(guard.owner.capacity())` | the exit assertions pass; the two instrumentation checks still fail. The trace of the second (`--trace --property`) builds write-set targets at `NULL + 8` and `NULL + 16` on the early-return path |
| the same, with an experimental `kani::assume(len < new_len && new_len <= cap)` in the harness (not admissible, to isolate the path) | the instrumentation checks still fail; the trace builds targets from pointers to an invalid object (`INVALID-1023`) at loop entry |
| disposable copy: the first attribute, loop body taking the slot by `NonNull::new_unchecked(guard.owner.storage.as_mut_ptr().add(index).cast())` instead of `storage.get_mut(index).ok_or(..)?` | no instrumentation failure; the exit assertions fail (the slice length is not framed) |
| disposable copy: that body and the `capacity() == on_entry(..)` attribute, no assumption | both loop harnesses verified (5.7 s, 18.2 s) |

So the instrumentation failure follows the shape of the product loop body (the
`get_mut(..).ok_or(..)?` form; the comparison is between the third and fourth
rows above, the same attribute with only the body changed). The working-tree
changes were reverted; the harness file, the disposable diff and the logs are
kept locally under `target/verification/i16/unit8/`. No machine-code
comparison was made: no product change is kept.

### Not done

Stopped before: `OWNERS['Scratch']` and `WRAPPERS['ScratchBuf']` in
`scripts/owner_closure.py`, the ScratchBuf constructor harnesses, the
per-owner split of `scratch_cloned_caller`, any status move, the registration
of closure harnesses and their controls in `scripts/verify_source.py`, the
exact-name selection of the four scratch model harnesses (needed before any
harness is added under `scratch::proofs::`, which `verify_scratch_slice.py`
and `verify.py` select by prefix with a pinned count of 4), and the checks of
task step 4 (none was needed: no committed file other than this document
changed).

### Row counts

Computed as in unit 7 (`counts.py`, local copy
`target/verification/i16/unit8/counts/counts.py`, before with
`premise_status.py` of `8d4b2be`, after with this tree, the same bindings on
disk): identical, as no script or binding changed.

| Disposition | Before | After |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | 38 | 38 |
| instantiated-kani+local | 37 | 37 |
| trust-boundary | 0 | 0 |
| premise-stated-not-proved | 983 | 983 |
| unproved | 18 | 18 |
| total | 1,181 | 1,181 |

The scratch summary on disk is from a run without `--kani`, so the four rows
bound to the two bounded scratch scenarios count as `unproved` here (the
bindings-only artifact noted in unit 1 step 9).

### Decisions for the owner

1. The `Scratch` loop store. Options: (a) a change of the loop body of
   `Scratch::try_resize_with_init` (the disposable form above removes the
   `get_mut` bounds check, so it changes behavior and machine code and is not
   proof-only); (b) another Kani or CBMC version; (c) accept the site as
   stated, leaving `Scratch` not closed. Without one of them no `Scratch` row
   can move.
2. A rule for a conjunct that is exactly the core-semantics trust item (a safe
   slice field or argument: `raw_valid` of borrowed storage, the source of a
   copy and its disjointness) beside a closed owner invariant. With it and (1),
   `scratch_prefix_caller`, `scratch_push_caller`, `scratch_truncate_caller`,
   `scratch_resize_init_caller` and the `Scratch` rows of
   `scratch_copy_caller` would be candidates; `scratch_pop_caller` would also
   need a discharge of `0<len` by a guard inside the function.
3. Whether to proceed with the `ScratchBuf` wrapper and the split of
   `scratch_cloned_caller` alone (the `ScratchBuf` row, 1 row) before (1) is
   decided.

### Continuation (owner decisions of 2026-11-29): the harness-side stub, stopped again

The owner approved the three decisions on 2026-11-29 ("추천대로"), without
option (a) (the raw-pointer loop body). Step 1 was a stub of
`<[MaybeUninit<T>]>::get_mut` in the loop harnesses only (`-Z stubbing`), with
core's documented semantics, under the approved `cfg(kani)` loop attribute
`original <= guard.owner.len() && guard.owner.len() <= new_len && guard.owner.capacity() == on_entry(guard.owner.capacity())`
in the working tree. The closure still does not close, so work stopped before
steps 2 and 3 (the trust-conjunct rule and the ScratchBuf wrapper). No product
file, script or status changed; the working-tree changes were reverted.

The stub (the shape Kani 0.68 accepts for an inherent method of a generic
impl: an associated function of a generic impl, so that its generics are an
impl `T` and a method `I`):

```rust
struct SliceStub<T>(core::marker::PhantomData<T>);
impl<T> SliceStub<T> {
    fn get_mut<I>(slice: &mut [T], index: I) -> Option<&mut I::Output>
    where
        I: core::slice::SliceIndex<[T]>,
    {
        assert!(core::mem::size_of::<I>() == core::mem::size_of::<usize>());
        let index: usize = unsafe { core::mem::transmute_copy(&index) };
        let found: Option<&mut T> = if index < slice.len() {
            Some(unsafe { &mut *slice.as_mut_ptr().add(index) })
        } else {
            None
        };
        unsafe { core::mem::transmute_copy(&core::mem::ManuallyDrop::new(found)) }
    }
}
// on the harness: #[kani::stub(<[MaybeUninit<()>]>::get_mut, SliceStub::get_mut)]
```

| Attempt | Result |
| --- | --- |
| `#[kani::stub(<usize as core::slice::SliceIndex<[MaybeUninit<()>]>>::get_mut, ..)]` (the trait impl that core's `get_mut` calls) | Kani compiler panic: "Instance ... slice::index::{impl#2}::get_mut ... needs further instantiation" |
| `core::slice::<impl [T]>::get_mut` | refused by the attribute parser ("not a path") |
| `<[MaybeUninit<()>]>::get_mut` with a free generic function | refused: "Cannot stub ... Expected type `&mut [T]` for parameter 1, but found `&mut [T]`" |
| the same with `SliceStub::get_mut` above, the index checked by `type_name` | stub applied; four new "Check that .. is assignable" failures (locals of the string comparison inside the loop) and the two write-set instrumentation failures |
| `SliceStub::get_mut` as above (index checked by size) | stub applied; still `__CPROVER_contracts_car_set_insert` "ptr NULL or writable up to size" and "CAR size is less than __CPROVER_max_malloc_size" (5.5 s) |
| diagnostic, disposable copy only: the stub, and `let Some(cell) = .. .get_mut(index) else { return Err(..) };` in place of `.ok_or(..)?` | the same two failures |

The only variant that verified is the disposable raw-pointer body (above),
which has no `Option<&mut MaybeUninit<T>>` local in the loop; the stub removes
core's body of `get_mut` but not that local, and the let-else diagnostic
removes `ok_or` but not that local. That the local is the cause is the
difference between these runs, not a trace of the write-set construction.

A newer verifier could not be tried: the latest tags are `kani-0.68.0` and
`cbmc-6.11.0` (`git ls-remote` of both repositories on 2026-11-29; crates.io
`kani-verifier` 0.68.0), the versions in use.

The stub harness file and the logs are kept locally
(`target/verification/i16/unit8/kept/closure_proofs_stub.rs`,
`target/verification/i16/unit8/alone/s1.log` to `s7.log`, `kept/e4-letelse-stub.log`).
Row counts are unchanged from the table above (no script, binding or status
changed).

### Steps 2 and 3 (owner approval of 2026-11-29): rule C and the ScratchBuf wrapper

The owner approved steps 2 and 3 independently of step 1 on 2026-11-29. Step 1
(the `Scratch` loop) was not touched: the borrowed `Scratch` is not an owner of
`scripts/owner_closure.py`, and its rows stay stated. No non-proof product file
changed: `git diff 8d4b2be -- src ':!src/**/*proofs.rs'` is empty.

**Rule C** (text in "Rule" above, committed before the implementation). In
`scripts/local_acceptance.py` a contract entry may list `trust` conjuncts, each
with one item of `premise_status.TRUST_BOUNDARY_ITEMS`; `split` refuses an
item outside `ADMITTED_TRUST = ('core-semantics',)`, a listed conjunct that is
missing or repeated, any other conjunct (as an undischarged local fact) and a
repeated `paired_storage`. A contract with trust conjuncts has the disposition
`instantiated-kani+trust` (`premise_status.INSTANTIATED_TRUST`), counted
separately by `source_certificate.py` (`DISPOSITIONS`); each row carries the
trust item in its evidence. `disposition` and `check` require Vec and the
contract's own wrapper closed. Rule A's `paired_storage` is required only for a
contract entry that uses the storage (`storage=False` for the clone caller);
the rule text permits it at most once.

**Exact-name selection.** `verify_scratch_slice.py` and the `scratch-slice`
Kani job of `scripts/verify.py` run the four scratch model harnesses by exact
name (`SCRATCH_MODEL_HARNESSES`), so that the closure harnesses under
`scratch::proofs::closure` do not change their selection or count; a unit test
pins both.

**ScratchBuf as a wrapper of Vec.** `WRAPPERS['ScratchBuf']`: the struct is
exactly `values: Vec<T, P, L>`, private, in `src/scratch/owned.rs`, which is the
module's only file and includes none; no helper receives the field and no
kernel is pinned (the heap-only kernel check is now per wrapper). Its six
literals map to two harnesses in `src/scratch/closure_proofs.rs` (included by
`src/scratch/proofs.rs` under `feature = "alloc"`), group `scratch-closure`
(loop contracts on):

| Harness (`scratch::proofs::closure::`) | Literals | Asserts | Solver time (alone) |
| --- | --- | --- | ---: |
| `closure_constructors_establish_the_invariant` | `new` (also `Default`, `TryDefault`), `try_with_capacity_in` (also `try_with_capacity`), `try_with_capacity_and_limit_in` (also `try_with_capacity_and_limit`), any request and limit word | the Vec invariant of the field and its zero-sized pairing (`as_slice().as_ptr()` is the dangling address) through the public getters; capacity at least the request; the limit | 3.1 s |
| `closure_from_vec_and_copies_establish_the_invariant` | `from_vec` of every Vec under its invariant (helper `closure_vec_owner`, owner Vec), `try_clone`, `try_clone_in` (`Budget::Unmetered`), both length policies | the same, the copied length, capacity at least the source's, the limit, and `into_vec` | 37.0 s |

Covers satisfied: a successful and a refused limited constructor, a nonempty
`try_clone` and `try_clone_in` under each policy. Solver controls (each a
product mutation in a disposable copy that must end in a counterexample):
`closure-scratchbuf-limit` (the limited constructor passes the capacity as the
limit), `closure-scratchbuf-clone-length` (`try_clone` drops the copy of the
values), `closure-scratchbuf-clone-in-length` (`try_clone_in` resizes to 0).
Closure controls (`owner_closure.py --controls`): Vec not closed (ScratchBuf
not closed), an added `kani::assume` in the copies harness (ScratchBuf not
closed, Vec closed), an unmapped lend `(&mut self.values).clear()`, a second
field, a write of the field and an unmapped literal (each fails the script).
`FOUNDATION_CONTROLS = 182`.

| Owner | Closed at `T = ()` | Dispositions | Uses the invariant of |
| --- | --- | --- | --- |
| `ScratchBuf` (wrapper of Vec) | yes | 6 harness | Vec |

**Per-owner splits** (`tools/memory-proof/scratch.verus.rs`,
`scripts/scratch_callers.py`). The ScratchBuf rows are bound to two new
maintained callers; the `Scratch` rows keep the old contracts.

| New contract | `requires` | Rows | Basis |
| --- | --- | ---: | --- |
| `scratch_buf_cloned_caller` | `start<=cap<=limit, byte_valid(cap,size)` | 1 (`ScratchBuf::try_extend_cloned`) | `instantiated-kani+local` (rule A: (i) only) |
| `scratch_buf_copy_caller` | `len<=cap<=limit, byte_valid(cap,size), paired_storage(s,cap,size)`, and the five source conjuncts `raw_valid(source)`, `source.cap==count`, `source.size==s.size`, `source.align==s.align`, the disjointness of `source` and `s` | 2 (`ScratchBuf::copy_admitted`) | `instantiated-kani+trust` (rule C: (i), (ii) and five conjuncts of `core-semantics`) |

`scratch_buf_copy_caller` derives `raw_valid(s)` from the pairing with the
proved lemma `paired_raw`. The scratch model repeats the three rule B
definitions of the heap model (`from_allocation`, `paired_storage`,
`paired_raw`); `local_acceptance.check_scratch` compares them as text and also
pins the scratch files' review hashes, the whole-body correspondence and the
binding of each split site. Three new Verus controls are detected: the copy
without `paired_storage`, the copy without the disjointness, the clone without
the `start <= index` test. Four existing control patterns were made unique
(they now name their own function's context); their mutations are unchanged.

Unit-test controls (`test_trust_rule_refuses_each_unsound_case`): an extra
conjunct (`count>0`), a changed trust conjunct (`source.cap>=count`), a
repeated trust conjunct, a repeated `paired_storage`, a trust conjunct listed
under `allocator-storage`, `public-unsafe-caller` or a name outside the list,
Vec or ScratchBuf not closed (in `check` and in `disposition`), a row in the
borrowed `Scratch`, in another ScratchBuf function or in another file, a
changed rule B definition and a split site bound back to the old contract:
each is refused. The borrowed `Scratch` contracts stay stated.

**Contracts.** Moved: the two new ScratchBuf contracts (3 rows). Left stated,
with the reasons of the table above: `scratch_prefix_caller`,
`scratch_push_caller`, `scratch_pop_caller`, `scratch_truncate_caller`,
`scratch_resize_init_caller`, and the `Scratch` rows of `scratch_copy_caller`
(4) and `scratch_cloned_caller` (1): `Scratch` is not closed (step 1). Rule C
would apply to the copy and to the storage conjuncts once it is;
`scratch_pop_caller` would still need a discharge of `0<len`, which rule C does
not cover.

**Run**, one at a time on this tree (Kani 0.68.0, CBMC 6.11.0, CaDiCaL):

- The two harnesses alone (`cargo kani --lib --exact`, loop contracts on,
  `--object-bits 10`): verified, 3.1 s and 37.0 s.
- `python3 scripts/owner_closure.py --controls`: pass, 85 s; Buffer, Vec,
  VecDeque, BinaryHeap and ScratchBuf closed; 21 of 21 controls detected.
- `python3 scripts/verify_source.py --group scratch-closure --mutations`: pass,
  607 s; 2 of 2 harnesses, 3 of 3 controls detected. (A first run was stopped
  before its end because `cargo fmt` then changed the harness file; it was
  rerun on the formatted tree.)
- `python3 scripts/verify_scratch_slice.py --kani --mutations`: pass, 280 s,
  `complete=True`; maintained callers 367 verified and 0 errors; 8 Kani
  harnesses by exact name (4 scratch, 4 slice); 16 solver and 7 text controls
  and 6 compiled controls detected; 25 bindings.
- `python3 scripts/verify_owner_protocol.py --mutations`: pass, 1,306 s,
  65 results, `source_closure_complete`, no reused prerequisite; bindings 480
  (91 state writes, 10 lends, 132 constructor fields, 181 unsafe callers),
  unchanged.
- `python3 scripts/test_verify.py`: 71 OK. `cargo fmt --all --check`: clean.

Not run: `cargo test` and clippy (no non-proof product file changed),
`scripts/source_certificate.py`, `scripts/verify_panic_paths.py`,
`scripts/verify_wrapping_memory.py`, Miri, the other `verify_source.py` groups
(their files did not change). No machine-code comparison: no product file
changed.

**Row counts** (`counts.py`, local copy
`target/verification/i16/unit8/counts/counts.py`; before with
`premise_status.py` and `local_acceptance.py` of `8d4b2be` and the ScratchBuf
rows under their names before the split, after with this tree; both on the
bindings of the runs above):

| Disposition | Before | After |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | 38 | 38 |
| instantiated-kani+local | 37 | 38 |
| instantiated-kani+trust | — | 2 |
| trust-boundary | 0 | 0 |
| premise-stated-not-proved | 987 | 984 |
| unproved | 14 | 14 |
| total | 1,181 | 1,181 |

The 3 moved rows are exactly the ScratchBuf rows (`try_extend_cloned` 1,
`copy_admitted` 2). Against the earlier unit 8 table (983 stated, 18
unproved), four rows moved from `unproved` to stated in both columns: the
scratch summary on disk now lists its Kani harnesses as verified (it was a run
without `--kani`), so the rows of the two bounded scratch scenarios count as
stated. The certificate itself was not run.

### `kani::loop_modifies` on the Scratch loop (approved by the owner on 2026-11-29): stopped

The owner approved `kani::loop_modifies` on 2026-11-29 ("승인") as part of the
approved `cfg(kani)`-only loop contract attributes, under the machine-code
identity check. Tried from `5b90b5c` in the working tree, the loop body
unchanged:

```
#[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_invariant(original <= guard.owner.len() && guard.owner.len() <= new_len && guard.owner.capacity() == on_entry(guard.owner.capacity())))]
#[cfg_attr(all(kani, jzap_loop_contracts), kani::loop_modifies(&guard.owner.len))]
```

Harness `borrowed::loops::closure_resize_with_init_preserves_the_invariant`
(the helper `closure_scratch` and harness of the earlier attempt, no
assumption), run alone (Kani 0.68.0, CBMC 6.11.0, CaDiCaL, `--object-bits 10`):
**failed** in 4.4 s. The two write-set instrumentation failures of the inferred
set (`car_set_insert`) and the exit assertions no longer fail; the failures are
11 "Check that .. is assignable" checks for places the explicit set does not
name: `slot`, `val`, `self->initialized` (the `InitSlot` flag, written inside
`InitSlot` methods) and the compiler temporaries `var_39`, `var_48`, `var_49`,
`var_50`, `var_58`, `var_75` (three checks). `slot` and `val` are declared
inside the loop body and the temporaries have no source name, so neither can be
named in an attribute placed on the loop (the same limit as unit 1 step 7,
task A). The `get_mut` stub adds locals of its own and was not combined with
it. Stopped here, as instructed; the working-tree changes were reverted (diff
and harness kept locally under `target/verification/i16/unit8/kept/`). No
product file, script or status changed, and the row counts are those of the
table above. No machine-code comparison was made.

### Verus direct-source of `Scratch::try_resize_with_init`: stopped

Tried from `3ca5f0b` within the existing `direct-source` basis, in a disposable
copy only: `verus_spec` on the function (`requires old(self).wf()`,
`ensures final(self).wf()`, with `wf` a `closed spec fn` in a
`cfg(verus_keep_ghost)` `verus!` block, as `Span` does), run as the
`entry = src/lib.rs` targets of `scripts/verify_direct_verus.py` run
(`--no-cheating`, the std-spec crate imported; Verus 0.2026.11.02.8bf68ee).
Each run stopped at a construct that the rules do not allow working around:

| Construct (`src/scratch.rs` unless noted) | Verus result | Why it stops the attempt |
| --- | --- | --- |
| `.map_err(InitError::Initialize)` and `.map_err(InitError::Storage)` in the loop | "Verus does not currently support using a datatype constructor as a function value" | needs a body change (a closure in its place); with that change only in the disposable copy, the run went on |
| `Scratch`, `Scratch::len`, `capacity`, `truncate`, `InitError` (`src/error.rs`) | "cannot use type/function ... ignored" until marked `verus_verify`; the struct (with its `&'a mut [MaybeUninit<T>]` field) is then accepted; field reads in a public `requires` need a closed spec | allowed ghost additions; not a blocker by itself |
| `NonNull::from(cell).cast()` | `NonNull::cast` is not supported; an `assume_specification` for it is refused ("trait bound mismatch"), with and without `T: ?Sized` | core declares `impl<T: PointeeSized> NonNull<T>` (1.95 `core/src/ptr/non_null.rs:205`), which the specification cannot state |
| `InitSlot<'a, T>` (`src/init.rs`: field `ptr: NonNull<T>`) | "`core::ptr::non_null::NonNull` is not supported"; an `external_type_specification` of `NonNull<T>` is refused ("trait bounds should match") | `pub struct NonNull<T: PointeeSized>` (`non_null.rs:76`). `InitSlot::new` and `finish` therefore cannot be verified in the run, and an `external_body` on them is not allowed |

Not reached, because the run stopped first: the `Rollback` drop guard and
`mem::forget`, the `FnMut(usize, &mut InitSlot<'_, T>)` callback with a
mutable-reference argument, `<[MaybeUninit<T>]>::get_mut`, and the unsafe
`drop_in_place` of `truncate`. No product file, script or status changed; the
probe diff and Verus logs are kept locally under
`target/verification/i16/unit8/verus-probe/`. No machine-code comparison was
needed.

### Rule D applied: the borrowed Scratch closes (approved by the owner on 2026-11-29)

The owner approved rule D (`guarded-store`, text in "Rule" above, committed
before the implementation) on 2026-11-29 ("가로 하자"). No non-proof product
file changed: `git diff 8d4b2be -- src ':!src/**/*proofs.rs'` is empty; the
loop of `Scratch::try_resize_with_init` carries no attribute.

**How each condition is checked** (`scripts/guarded_store.py`, `check`):

| Condition | Mechanical check |
| --- | --- |
| 1. Immutable bound | `capacity()` and `len()` are pinned as whole definitions; the struct text is pinned; in `src/scratch.rs` and the non-proof files under `src/scratch/` (no `#[path]` except proof files) every member access `.storage` is the receiver of `len`, `as_ptr`, `as_mut_ptr`, `get_mut` or `get_unchecked`; the only literal is `Self { storage, len: Checked::new(0) }` in `new`; the scanner inventory has no write, compound write, mutable borrow or pattern binding of `storage`, and no other literal sets it |
| 2. Dominating admission | the comment-stripped body is pinned by sha256 (`264e74e4..`); a statement splitter parses it into top-level statements; exactly one is the expression statement `geometry::admitted_end(0, new_len, self.capacity()).ok_or(InitError::Storage(Error::Capacity))?;`, before the loop; no earlier statement loops, has a label or stores; the signature (pinned) has `new_len: usize` without `mut`; `new_len` is never rebound (`let new_len`), assigned or mutably borrowed; `let guard = Rollback { owner: self, original, };` is bound once, between admission and loop, never `mut`, never assigned, `*guard.owner` never replaced, and the body has no `mem::swap`, `replace` or `take` |
| 3. Loop guard and value | exactly one top-level `while guard.owner.len() < new_len { .. }`; its body's first two statements are `let index = guard.owner.len();` and `let next = geometry::initialized_next(index, new_len);`, its last is `guard.owner.len = Checked::new(next);`; that store is the only length write in the function and occurs nowhere else; `index` and `next` are not rebound in between |
| 4. Arithmetic | the `verus_spec` texts of `admitted_end` and `initialized_next` are pinned; `guarded_store_step` (`tools/direct-verus/scratch-slice.rs`, pinned) calls both product kernels and is verified in the direct target `scratch-slice` (`minimum` 10): `index < new_len` and a `Some` admission give `next == index + 1 <= new_len <= cap` |
| 5. Scope | `SITES` has exactly this key; `check` refuses any other |

**Controls** (`guarded_store.controls`, each a change in a disposable copy,
checked with the body hash off except for the hash control; 11 of 11
detected): the admission removed; moved after the loop; its result ignored
(`let _ = ..;` without `?`); `new_len` rebound between the guard and the loop;
the stored value `add(index, 2)`; a write `self.storage = &mut []`; a call of
`split_off_first_mut` on the field; a second store; a changed body (hash);
a changed kernel specification; a changed `guarded_store_step`. Solver
controls in `verify_direct_verus.py --target scratch-slice --mutations` (5 of 5
detected): the existing four kernel mutations, among them `initialized_next`
returning `add(index, 2)` and the admission comparison reversed, and a new one,
`guarded_store_step` admitting `index` instead of `new_len`.

**`OWNERS['Scratch']`** (words `storage`, `len`; invariant
`owner.len.get() <= owner.storage.len()`, pinned; helper `closure_scratch`, a
dangling `&mut [MaybeUninit<()>]` of any length, assuming only the invariant;
a borrow or pattern binding of a Scratch word fails the script):

| Site | Disposition |
| --- | --- |
| `new` literal | harness `borrowed::closure_constructor_establishes_the_invariant` |
| `try_push`, `pop`, `truncate`, `copy_admitted`, `try_resize` stores | harnesses `borrowed::closure_{push,pop,truncate,extend_copy,resize}_..` |
| `try_resize_with_init` loop store | `guarded-store` (rule D) |

Six solver controls in the `scratch-closure` group (each store or the
literal publishing a wrong length, the truncate guard weakened), 6 of 6
detected; `FOUNDATION_CONTROLS = 188`. Closure controls
(`owner_closure.py --controls`, 26 of 26): the rule D site mapped to
`uncovered` (Scratch not closed), an added `kani::assume` in the push harness
(Scratch not closed), an unmapped store, the admission ignored (the script
fails on the body pin), a `&mut self.storage` (the script fails).

| Owner | Closed at `T = ()` | Dispositions |
| --- | --- | --- |
| `Scratch` | yes | 6 harness, 1 guarded-store |

**Contracts.** Rule C with owner `Scratch` (no wrapper):
`scratch_prefix_caller` (invariant `len<=s.cap`, trust `raw_valid(s)`),
`scratch_push_caller`, `scratch_truncate_caller` (`old<=cap`),
`scratch_resize_init_caller` (trust `raw_valid(s)`, `s.cap==cap`) and
`scratch_copy_caller` (those two and the five source conjuncts) are
`instantiated-kani+trust`; `scratch_cloned_caller` (`start<=cap` only) is
`instantiated-kani+local`. The split now accepts the owner invariant's
conjuncts in any position, each exactly once. Reading recorded here: rule A
(1) asks for the rule B pairing in the closure; Scratch has no allocation, its
contracts use no `paired_storage` conjunct, and the storage validity is the
rule C trust conjunct, so the pairing clause has nothing to apply to.
The owner confirmed this reading on 2026-11-29: the validity of a borrowed
`&mut [MaybeUninit<T>]` is guaranteed by the type system for every safe
caller, and is broken only by undefined behavior that a caller's own `unsafe`
code has already caused before the library runs.
`scratch_pop_caller` stays stated (`0<len` from the `is_empty` guard in `pop`).
Unit-test controls: Scratch not closed, a row in another function or in
`Scratch<'a, u8>`, a listed storage conjunct dropped from the trust list, the
owner invariant missing, and the rule D table and controls
(`test_guarded_store_rule_refuses_each_defect`).

**Run**, one at a time:

- `python3 scripts/guarded_store.py --controls`: pass, 12 s, 11 of 11.
- `python3 scripts/owner_closure.py --controls`: pass, 126 s; Buffer, Vec,
  VecDeque, Scratch, BinaryHeap and ScratchBuf closed; 26 of 26.
- `python3 scripts/verify_direct_verus.py --target scratch-slice --mutations`:
  pass, 10 s; 10 verified, 0 errors; 5 of 5 controls.
- `python3 scripts/verify_source.py --group scratch-closure --mutations`: pass,
  643 s; 8 of 8 harnesses (the six Scratch harnesses 0.04 s to 2.7 s), 9 of 9
  controls.
- `python3 scripts/verify_scratch_slice.py --kani --mutations`: pass, 257 s,
  `complete=True`, 367 verified and 0 errors.
- `python3 scripts/verify_owner_protocol.py --mutations`: pass, 1,306 s, 65
  results, `source_closure_complete`, no reused prerequisite, bindings 480
  unchanged.
- `python3 scripts/test_verify.py`: 72 OK. `cargo fmt --all --check`: clean.

Not run: `cargo test` and clippy (no non-proof product file changed),
`scripts/source_certificate.py`, `scripts/verify_panic_paths.py`,
`scripts/verify_wrapping_memory.py`, Miri; no machine-code comparison (no
product file changed).

**Row counts** (`counts.py`, local copy as above):

| Disposition | `8d4b2be` | `56208c9` | Now |
| --- | ---: | ---: | ---: |
| solver-and-source-connected | 105 | 105 | 105 |
| instantiated-kani | 38 | 38 | 38 |
| instantiated-kani+local | 37 | 38 | 39 |
| instantiated-kani+trust | — | 2 | 14 |
| trust-boundary | 0 | 0 | 0 |
| premise-stated-not-proved | 987 | 984 | 971 |
| unproved | 14 | 14 | 14 |
| total | 1,181 | 1,181 | 1,181 |

Against `56208c9`, 13 rows moved, all in `src/scratch.rs`: 12 to
`instantiated-kani+trust` (prefix 2, push 1, truncate 2, resize_init 3,
copy 4) and 1 to `instantiated-kani+local` (cloned). Of the 18 rows of the
seven contracts, 16 are accepted; the 2 `pop` rows stay stated. The
certificate itself was not run.

## Unit 9: String

Stopped on 2026-11-29 at the first stop condition met ("a closure that does
not close"; closing it needs a new rule). No product file changed: `git diff
59cc582 -- src` is empty, and no script, binding or status changed. The design
report (`target/verification/i16/designs/unit-9-no-product-change.md`, local)
was written from reading the source and the scanner inventory
(`caller_bindings.inventory` over the String files, kept locally under
`target/verification/i16/unit9/`).

### The 6 contracts

Bound by `scripts/verify_string.py` (`CONTRACTS`) to the 14 unsafe-block rows
of the String files; the maintained text is `tools/memory-proof/string.verus.rs`.

| Contract | `requires` | Rows |
| --- | --- | ---: |
| `string_push_caller` | `len<=cap, 1<=width<=4, raw_valid(s), s.cap==after` | 2 (`String::try_push`, `encoding::write_scalar`) |
| `string_replace_caller` | `len<=cap, raw_valid(s), s.cap==after, raw_valid(text), text.cap==inserted, same_element(text,s), apart(text,s)` | 1 (`try_replace_range`) |
| `retain_next` | `written <= read, read < original, 1 <= width <= 4, width <= original - read` | 2 (`try_retain`: the `from_utf8_unchecked(bytes)` block and the scalar copy) |
| `retain_restore` | `written <= read <= original` | 1 (`Retain::drop`) |
| `string_drain_restore` | `start<=end<=old` | 1 (`Drain::drop`) |
| `kani:string::proofs::scalar_encoding_fits_four_bytes_and_is_utf8` | none in text; the stated premise is the UTF-8 type invariant of the owner bytes | 7 (`as_str`, `as_mut_str`, `into_std`, `try_from_std_in`, `from_raw_parts`, `try_into_boxed_str`, `leak`) |

### String is a wrapper of one `Vec<u8>` word

Checked from the source: `#[repr(transparent)] pub struct String<P, L> { bytes:
Vec<u8, P, L> }`, the field private; only `src/string.rs` and its child files
(`convert`, `edit`, `encoding`, `numeric`, `traits` and two proof files, no
`#[path]`) can name it; `src/fmt.rs` and `src/shared/convert.rs` use public
methods only. The scanner inventory of the non-proof String files has 15
struct literals of `String` (`new`, `new_in`, `with_limit_in`,
`try_with_capacity_in`, `try_with_capacity_and_limit_in`, `try_from_str_in`,
`try_split_off`, `try_from_utf8`, `from_utf8_unchecked`, `try_from_std_in`,
`from_raw_parts`, the rejection value of `try_into_boxed_str`,
`from_boxed_str`, `try_clone`, `try_clone_in`), 2 lends of the field
(`&mut other.bytes` in `try_append`, `&mut self.bytes` in the public unsafe
`as_mut_vec`), and no write, pattern binding or `mem::swap`/`replace`/`take`
of it. Every other change of the Vec words is a Vec method called on the
field (`try_reserve`, `try_set_len`, `try_extend_copy`, `truncate`, `clear`,
`try_split_off`, `try_append`, `try_extend_copy_from_within`, the
`Vec<u8>`-only `try_write_fmt`, ...); the byte writes go through
`Vec::as_mut_ptr`. The guards `Retain` (`read`, `written`, `original`),
`Drain` (`start`, `end`, `chars`) and `Append` (`original`) hold their own
cursor words.

Unlike BinaryHeap and ScratchBuf, the inner owner is never generic: String
has no element type, and every String site runs `Vec<u8>`.

### Why the String wrapper does not close under the approved bases

- The Vec closure is at `T = ()` for whole methods, and at `u8`, `u64`,
  `[u64; 200]` and a 64-aligned type only for the pointer-free capacity paths
  with the storage functions stubbed; the sized fixture's pointer names no
  storage and no element is read or written (`closure_sized_owner`). That is
  the approval of 2026-11-26 ("a zero-sized element for whole methods; sized
  elements for the pointer-free capacity paths").
- The String sites and the two memory contracts rest on whole Vec methods at
  `u8` (`try_set_len`, `try_extend_copy`, `truncate`, `try_split_off`,
  `try_append`, `try_clone`, `try_extend_copy_from_within`) and on byte
  writes through `as_mut_ptr`. Neither is in an approved instantiation, and
  the sized fixture cannot run them.
- `owner_closure.wrapper_report` closes a wrapper when its inner owner is
  closed and every literal and lend has an admissible harness, and reports it
  at the zero-sized element. For String every harness would run at `u8`, so
  a String entry would be reported closed while the Vec closure it rests on
  does not cover `Vec<u8>`. That entry was not written.

Closing String needs one of two owner decisions, not taken here: (a) a rule
that carries the `T = ()` closure of the Vec length and capacity words over to
`Vec<u8>` for whole methods, or (b) an approved instantiation of whole Vec and
String methods at `u8` with real storage for every word, which Kani cannot
allocate (bounded storage would be a small finite check, which the project
rules do not accept as a substitute for an all-word proof).

### Which contracts could move, and why none does

| Contract | Disposition | Reason |
| --- | --- | --- |
| `string_push_caller` | stays stated | `len<=cap` is the `Vec<u8>` invariant (blocked by the closure above); `raw_valid(s), s.cap==after` would be restated as the rule B text `paired_storage` (a model restatement, as for the heap); `1<=width<=4` (`ch.len_utf8()`) has a possible rule A discharge, a precondition stub of the product callee `encoding::write_scalar` at the row |
| `string_replace_caller` | stays stated | owner and storage as above; the four text conjuncts are the safe `&str` argument and its disjointness from the `&mut` owner, the rule C item `core-semantics` |
| `retain_next` | stays stated | no owner conjunct: the Retain cursor state (`written<=read` a loop invariant, `read<original` the loop guard), a char fact and `width<=original-read`, which in the product follows from the UTF-8 validity of the unread suffix; the callees in both blocks are `core` functions and `Vec::as_mut_ptr`, so rule A has no stub to place, and a guard state is not a basis |
| `retain_restore` | stays stated | the Retain guard state at its drop glue; no product caller to verify and no callee that sees the cursors |
| `string_drain_restore` | stays stated | all-local; the block calls the product kernel `numeric::drain(self.start, self.end, owner.len())`, so a precondition stub of it is a possible rule A discharge, but rule A still needs String closed |
| UTF-8 contract | stays stated | below; no basis is proposed |

`trust-boundary`: no contract rests as a whole on one fixed item. One row
does: the `from_raw_parts` block (`Vec::from_raw_parts(ptr, len, cap, policy,
limit)` in the public unsafe `String::from_raw_parts`) rests only on its
caller's documented contract (the item "public unsafe caller", which names
`String::from_raw_parts`); it is bound to the UTF-8 contract together with six
rows that do not.

### The UTF-8 invariant

It is the stated premise of the sixth contract, which names the Kani harness
`scalar_encoding_fits_four_bytes_and_is_utf8` (a property of core's
`encode_utf8` for every `char`); the product encoder is tied to core's by
`direct_encoder_matches_core_for_every_scalar` (`encoding::write_scalar`
writes exactly `char::encode_utf8`'s bytes for every `char` and every initial
buffer). It is not in the `requires` of the five maintained contracts. In the
product it is the source of `width <= original - read` of `retain_next` and of
the validity of the `from_utf8_unchecked(bytes)` block of `try_retain`, a row
bound to `retain_next`, whose `requires` states only cursor arithmetic.

Public unsafe functions (the scanner lists exactly four `unsafe fn` in the
String files): `from_utf8_unchecked`, `from_raw_parts` and `as_mut_vec` are
public and rest on the item "public unsafe caller" (their docs state the UTF-8
obligation); `encoding::write_scalar` is `pub(super)` and internal. The safe
getter `as_mut_ptr` has no doc comment stating the UTF-8 obligation of writes
through the pointer (an observation; nothing changed).

Paths inside the library that establish or keep UTF-8, each of which would
need a proof (none has one over every mutator): the empty constructors; copies
of a safe `&str` (`try_from_str_in`, `try_from_char`, borrowed
`try_from_cow_in`, `try_push_str`, the text of `try_replace_range`,
`try_clone_from`); core validation (`try_from_utf8`, `try_from_utf8_lossy_in`);
adoption (`try_from_std_in`, owned `try_from_cow_in`, and `from_boxed_str`,
which rests on the jzap `Box<str>` invariant); the scalar encoder (`try_push`
and through it the UTF-16, char-iterator and lossy constructors); the
boundary-checked edits (`truncate`, `try_split_off`, `try_insert(_str)`,
`try_replace_range`, `remove`, `try_extend_from_within`, `try_drain` with
`Drain::drop`, `pop`); the whole-scalar compaction of `try_retain` with
`Retain::drop` on return, callback error and unwind; the concatenations
(`try_append`, `try_write_fmt`, `try_extend_(fallible_)texts` with the
`Append` guard); the owner copies (`try_clone`, `try_clone_in`); and the
`&mut str` borrows that core keeps valid (`as_mut_str`, `get_mut`, `leak`).

### Not done

Stopped before: a `WRAPPERS['String']` entry, String closure harnesses and
their controls, any restatement of `string_push_caller` or
`string_replace_caller`, precondition-stub discharges, any status move, the
exact-name selection of the nine String model harnesses (needed before any
harness is added under `string::proofs::`, which `verify_string.py` (pinned
count 9) and the `string` Kani job of `scripts/verify.py` select by prefix), and the checks of task step 4 (none was
needed: no committed file other than this document changed). No
machine-code comparison was made: no product file changed.

### Row counts

Computed as in unit 8 (`counts.py`, local copy
`target/verification/i16/unit9/counts/counts.py`, before with
`premise_status.py` and `local_acceptance.py` of `59cc582`, after with this
tree, the same bindings on disk): identical, as no script or binding changed.

| Disposition | Before | After |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | 38 | 38 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 0 | 0 |
| premise-stated-not-proved | 971 | 971 |
| unproved | 14 | 14 |
| total | 1,181 | 1,181 |

The 14 String rows: 7 stated (push 2, replace 1, `retain_next` 2,
`retain_restore` 1, `string_drain_restore` 1) and the 7 rows of the UTF-8
contract `unproved` here, because the string summary on disk is from a run
without `--kani` (the bindings-only artifact noted in unit 1 step 9); a
certificate run with its Kani stage would count them as stated.

### Decisions for the owner

1. The instantiation of the String wrapper: (a) a rule that carries the
   `T = ()` Vec closure of the length and capacity words to `Vec<u8>` for
   whole methods, (b) another instantiation, or (c) leave String not closed.
   Without one of them no String row can move under rules A or C.
2. With (1): restate `string_push_caller` and `string_replace_caller` over the
   Vec owner state and the rule B storage (model only), with `1<=width<=4`
   discharged by a precondition stub of `encoding::write_scalar` and the text
   conjuncts under rule C; and whether `string_drain_restore` may be
   discharged by a precondition stub of `numeric::drain` (all its conjuncts
   are local).
3. Whether to rebind the `String::from_raw_parts` row to a contract of its own
   with the basis `trust-boundary` (item "public unsafe caller").
4. The UTF-8 invariant has no basis; the guard cursor states of `Retain` and
   `Drain` have none either.

### Rule E: stopped at the first probes (owner approval of 2026-11-29)

The owner approved the recommendations on 2026-11-29 ("추천대로"): rule E
(text in "Rule" above, committed before any implementation), the rebinding of
the `String::from_raw_parts` row, and the UTF-8 invariant out of scope. Work
on rule E stopped at the stop condition "Kani cannot handle the stubbed
storage". The stopping point is the probes below, made in a disposable copy
of the tree (`git archive 48b105f`), one harness at a time (Kani 0.68.0,
CBMC 6.11.0, `--object-bits 10`, `-Z stubbing`, `--cfg jzap_closure_stubs`).
The probes were added to `mod sized` of `src/vec/growth_proofs.rs` and reuse its
recording `allocate`/`reallocate`/`deallocate` stubs and its fixture
`closure_sized_owner::<u8, _>` (a fake address recorded in `LIVE`). The probe
diff and logs are kept locally under `target/verification/i16/unit9/probe/`.
No file of the tree changed except this document. No product file, script,
binding or status changed.

| Probe | Stubs beyond storage | Result |
| --- | --- | --- |
| `Vec<u8>::try_extend_copy`, any owner, a source of any length built with `core::slice::from_raw_parts` on a fake address | `copy_nonoverlapping` (asserts the destination range inside `LIVE`) | failed: the pointer offset `ptr.add(len)` ("Kani does not support reasoning about pointer to unallocated memory"; "Offset result address must equal original pointer address plus offset"), and `from_raw_parts` in the harness ("dereference failure: pointer invalid"); 4.5 s |
| the same, with the stub `<*mut u8>::add` → `wrapping_add` | `copy_nonoverlapping`, `add` | the offset failure is gone; the harness's own `from_raw_parts` still fails, and so does the copy stub's range assertion on that run (not analysed further: it did not recur once the source was built as below); 5.3 s |
| the same, source built by `transmute::<(*const u8, usize), &[u8]>` (checked after: length and address) | `copy_nonoverlapping`, `add` | **verified**, cover satisfied (a successful growing copy of a nonempty source); 5.3 s |
| `Vec<u8>::as_slice` on the fixture owner | `add` | failed: `core::slice::from_raw_parts` ("dereference failure: pointer invalid", `core/src/slice/raw.rs:139`); 0.8 s |
| `String::truncate(at)` for any `at`, on a String over the fixture owner | `add`, `core::slice::from_raw_parts` (asserts the range inside `LIVE`, returns the fat pointer by `transmute`) | failed: `str::is_char_boundary` reads `self.as_bytes()[index]` (`core/src/str/mod.rs:396`): "dereference failure: pointer NULL / outside object bounds / dead object"; 1.5 s |

What this shows:

- Pointer arithmetic on the fake address works once the offset is stubbed,
  and a method that only copies bytes between raw pointers (the
  `try_extend_copy` probe) verifies over every word.
- A safe reference on the stubbed storage does not. `Vec::as_slice` and
  `as_mut_slice` build one with `core::slice::from_raw_parts(_mut)`, and Kani
  checks that its pointer is valid. If that function is stubbed too, `core`
  then reads the bytes through the reference by indexing a place (not a
  call), and Kani finds no object there. The stubbed storage has no
  contents.
- The String methods read the owner bytes through such references in their
  own bodies: `boundary` (`is_char_boundary`) in `truncate`, `try_split_off`,
  `try_replace_range`, `try_insert(_str)`, `remove`, `try_extend_from_within`
  and `try_drain`; `chars()` in `pop`, `remove`, `try_retain` and the `Drain`
  iterator; `core::str::from_utf8` in `try_from_utf8`. On the `Vec<u8>` side,
  the whole-method closure would also need every Vec site at `u8`, including
  the methods that hand element references to callbacks or comparisons
  (`try_retain_mut`, `try_dedup_by`, `try_extract_if`, the drain and splice
  iterators, `try_clone`) and the VecDeque site `into_vec`, whose `T = ()`
  harness assumes the VecDeque invariant.

Going further would need stubs of `core` reading functions
(`is_char_boundary`, `str::get`, `Chars::next`/`next_back`/`as_str`,
`from_utf8`, slice construction), each returning an arbitrary result that
includes the documented one, because the stubbed storage has no bytes. Those
functions are not memory operations, and rule E lists only the allocator and
memory operations. That is a rule beyond the one approved, so work stopped
here.

Not started, because work stopped first: rule E harnesses, stub pins and
controls; the exact-name selection of the nine String model harnesses;
`WRAPPERS['String']`; the push/replace restatements and their discharges;
`string_drain_restore`; the rebinding of the `String::from_raw_parts` row
(item 2 of the approval). The checks of the request (owner closure
controls, `verify_source.py` groups, `verify_string.py --kani --mutations`,
`verify_owner_protocol.py --mutations`, `test_verify.py`, `cargo fmt`) were
not run. No committed file other than this document changed. Row counts are
those of the table above (`counts.py` against `59cc582`: identical, no script
or binding changed).

Decisions for the owner:

1. Whether rule E may also admit stubs of the `core` slice and `str` reading
   functions that the String and Vec<u8> methods call (slice construction,
   `is_char_boundary`, `str::get`, the `Chars` methods, `from_utf8`), each
   returning an arbitrary value that includes the documented result and
   asserting that its range lies inside the recorded allocation. The
   String's length invariant does not depend on the byte contents. A
   closure on these stubs would still not cover place reads inside `core`
   bodies that are not stubbed.
2. How the `Vec<u8>` closure treats the Vec methods that give element
   references to user code (`try_retain_mut`, `try_dedup_by`,
   `try_extract_if`, iterators) and the joint VecDeque site at `u8`.
3. Whether to carry out item 2 (the `String::from_raw_parts` rebinding)
   independently of rule E.

### The `String::from_raw_parts` row as `trust-boundary` (owner approval of 2026-11-29)

The owner approved this rebinding independently of rule E. Rule E stays on
hold, and no stub of a `core` reading function was added. No product file
changed: `git diff 7698ac7 -- src` is empty.

**Exact-name selection first.** `scripts/verify_string.py` runs the nine
String model harnesses by exact name (`HARNESSES`, with `--exact`), and
checks that the harnesses Kani reports are exactly these nine. The
`string` Kani job of `scripts/verify.py` does the same
(`STRING_MODEL_HARNESSES`) and keeps the options of its earlier prefix
selection (no `--cbmc-args`). The unit test
`test_string_model_harnesses_are_selected_by_exact_name` pins both. No
harness was added under `string::proofs::`.

**Contract.** The unsafe block `Vec::from_raw_parts(ptr, len, cap, policy,
limit)` of the public unsafe `String::from_raw_parts` is bound to a new
maintained caller in `tools/memory-proof/string.verus.rs` (it was bound to the
UTF-8 contract):

```
spec fn string_raw_parts_contract(s:RawStorage,len:usize,cap:usize,limit:usize)->bool {
    len<=cap && cap<=limit && raw_valid(s) && s.cap==cap && s.size==1 && s.align==1
}
fn string_raw_parts_caller(s:RawStorage,len:usize,cap:usize,limit:usize)
    requires string_raw_parts_contract(s,len,cap,limit),
    ensures len<=cap, cap<=limit, raw_valid(s),
{
}
```

The spec writes out the words and byte storage of the documented contract
("All Vec::from_raw_parts allocation, initialized-prefix, limit and budget
requirements apply. The initialized prefix must additionally be valid
UTF-8."). Nothing in the library establishes that contract; its caller
states it. `premise_status.TRUST_BOUNDARY` maps the contract to
`public-unsafe-caller`. `premise_status.check_trusted`, run by
`check_instantiated` (and so by the certificate), accepts it only when all of
the following hold:

- the maintained `requires` is exactly the one pinned conjunct
  `string_raw_parts_contract(s,len,cap,limit)`;
- the spec definition equals its pinned text;
- `src/string/convert.rs` has the pinned signature
  `pub unsafe fn from_raw_parts(ptr: NonNull<u8>, len: usize, cap: usize,
  policy: P, limit: L) -> Self`;
- every row of the contract is in `String::from_raw_parts`;
- the item is in the fixed list, and every `TRUST_BOUNDARY` contract has a
  pinned text.

`source_certificate.obligations` also calls `check_instantiated` when any row
is `trust-boundary`. The evidence of the stated UTF-8 entry names the
rebinding. The UTF-8 invariant over every mutator stays stated, and no
`as_mut_ptr` doc comment was added.

**Controls.** The unit test `test_trust_boundary_contract_is_exactly_one_fixed_item`
checks that each of the following is refused:

- a second, unrelated conjunct (`string_raw_parts_contract(..), len>0`),
  one placed before the item (`len<=cap, string_raw_parts_contract(..)`),
  and the item replaced by `len<=cap`;
- a changed spec (an added `len>0`);
- the function made `pub(crate)`;
- a row in `into_std`, in another file or in another impl;
- an empty pinned table;
- an item outside the fixed list.

An unverified contract stays `unproved`. A Verus control in
`verify_string.py`, `raw_parts_without_contract` (the `requires` removed),
is detected: 366 verified and 1 error, against 367 and 0 for the model.

**Run**, one at a time:

- `python3 scripts/verify_string.py --kani --mutations`: pass, 336 s; the
  model 367 verified and 0 errors; 8 solver controls (7 earlier and the new
  one) and the compiled pointer control detected; the nine Kani harnesses by
  exact name; 14 bindings, `from_raw_parts` bound to
  `string_raw_parts_caller`.
- `python3 scripts/verify_owner_protocol.py --mutations`: pass, 1,139 s;
  65 results, `source_closure_complete`, no reused prerequisite; bindings
  480, unchanged.
- `python3 scripts/test_verify.py`: 74 tests, OK, 157 s.
- `cargo fmt --all --check`: clean.

Not run: `owner_closure.py --controls` and the `verify_source.py` groups
(their inputs did not change: no owner, wrapper or harness was added),
`scripts/source_certificate.py`, `scripts/verify_panic_paths.py`,
`scripts/verify_wrapping_memory.py`, Miri, and `cargo test` and clippy (no
non-proof Rust file changed). No machine-code comparison was needed: no
product file changed.

**Row counts.** `counts.py` against `59cc582`, using the bindings of the runs
above; before, the rebound row is counted under its old contract:

| Disposition | `59cc582` | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | 38 | 38 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 0 | 1 |
| premise-stated-not-proved | 978 | 977 |
| unproved | 7 | 7 |
| total | 1,181 | 1,181 |

One row moved, the `String::from_raw_parts` block, from stated to
`trust-boundary`. Against the earlier unit 9 table (971 stated, 14
unproved), the 7 UTF-8 rows count as stated in both columns. The reason is
that the string summary on disk now comes from a `--kani` run, which lists
the Kani contract as verified (the bindings-only artifact). Of the 14 String
rows, 1 is now `trust-boundary` and 13 are stated: UTF-8 6, push 2,
replace 1, `retain_next` 2, `retain_restore` 1, `string_drain_restore` 1.
The certificate itself was not run.

## Unit 2: Budget ledger

Stopped on 2026-11-29 at the stop condition "a closure that does not close".
No product file changed: `git diff b58e17d -- src` is empty, and no script,
binding or status changed. The design report
(`target/verification/i16/designs/unit-2-no-product-change.md`, local) and the
survey of the stated rows after unit 9
(`target/verification/i16/designs/survey-after-unit-9.md`, local) were written
from reading the source, the maintained contracts and the scanner inventory
(`caller_bindings.inventory`, kept locally under `target/verification/i16/unit2/`).
No solver was run.

### Survey after unit 9

The unit 9 counts method, rerun on this tree: 977 stated rows, by area and
by the unit of their contract.

| Area | Stated | Units of the contracts |
| --- | ---: | --- |
| `src/boxed*` | 122 | 2: 94, 1: 28 |
| `src/init*` | 26 | 1: 26 |
| `src/budget*` | 47 | 2: 28, 6: 18, 10: 1 |
| `src/shared*`, `src/rc*` | 120 | 6: 120 |
| hash | 111 | 5: 111 |
| btree | 222 | 3: 221, 10: 1 |
| `src/deque*` | 100 | 4: 85, 10: 15 |
| `src/vec*` | 164 | 1: 148, 2: 16 |
| `src/string*` | 13 | 9: 13 |
| other | 52 | 1: 22, 2: 15, 10: 10, 7: 3, 8: 2 |

Box and init are not units of their own, and no contract is specific to
either:

- **Box.** 94 of the 122 Box rows bind unit 2 contracts:
  `transferred_credit` 65, `allocation_credit` 24, `reallocation_credit` 3
  and `released_credit` 2. Their premise is the ledger invariant together with
  charge ownership: the Box holds the charge that its layout and policy name.
  The other 28 bind unit 1 contracts: `boxed_to_owner` 16 (the count and byte
  bound of a Box slice that becomes a Vec), `cursor_before_read` 8 (the Span
  cursor of the Box slice `IntoIter`), and `buffer_span` 2 and
  `reservation_before_bulk_write` 2 (`Buffer`).
- **init.** The 26 init rows bind unit 1 contracts:
  `prefix_storage_connection` 23, `buffer_span` 2 and `admitted_cursor` 1.
  Their premises are the destination extent supplied by the caller's storage
  owner and returning callbacks, and for `admitted_cursor` the `requires` of
  the directly verified `init::driver::run`. They do not depend on the
  ledger.

Of unit 2's 15 contracts, 10 have certificate rows (153 rows, all stated). The
five adapters `reserved`, `reserve`, `commit`, `cancel` and `release` are the
contracts of the modular-call entries of `src/budget_numeric.rs` in
`verify_wrapping_memory.FAMILIES` and have no certificate row.

### The 15 contracts

| Contract | `requires` | Rows |
| --- | --- | ---: |
| `ledger_reserve` | `wf`, `bytes <= available`, a fresh key | 3 (`MemoryBudget::reserve`) |
| `ledger_commit`, `ledger_cancel` | `wf`, the key pending | 3 (`Reservation::commit`), 2 (`Reservation::drop`, `Charge::drop`) |
| `ledger_release` | `wf`, the key charged | 2 (`MemoryBudget::release`) |
| `reserved`, `reserve` | `occupied + available <= limit` | modular entries only |
| `commit`, `cancel` | the same and `bytes <= limit - available - occupied` | modular entries only |
| `release` | the same and `bytes <= occupied` | modular entry only |
| `allocation_credit` | `wf`, `bytes <= available`, a fresh key | 34 |
| `reallocation_credit` | `owns(l, old)`, `new_bytes <= available`, a fresh key | 11 |
| `released_credit` | `owns(l, c)` | 7 |
| `transferred_credit` | `owns(l, c)`, the same policy and bytes | 73 |
| `concurrent_commit_preserves_tokens` | `0 <= bytes <= reserved`, `reserved + occupied <= limit` | 17 |
| `kani:budget::panic_proofs::reservation_and_commit_preserve_every_valid_state` | the fixture assumes `occupied + available <= limit` | 1 (`OwnedBudget::reserve`) |

`wf` is the ghost ledger of `tools/direct-verus/budget-ledger.rs`:
`occupied` is the sum of the live charges and `limit - occupied - available`
the sum of the live reservations. `owns(l, c)` adds that the credit `c` is a
live charge of `c.bytes` in that ledger. So every contract except `reserved`,
`reserve` and the Kani row rests on charge ownership.

### Owners

Checked from the source and the scanner inventory:

| Owner | Words | Constructor | Writes | Lends and swaps |
| --- | --- | --- | --- | --- |
| `MemoryBudget` (`src/budget.rs`) | `limit`, `occupied: Cell`, `available: Cell`, private | the `new` literal | five `Cell::set` stores, which the scanner records as `protocol_method` rows: `reserve` (`available`), `release` (`occupied`, `available`), `Reservation::commit` (`occupied`), `Reservation::drop` (`available`) | every `&self` method (a `&MemoryBudget` is a write capability). Holders: the tokens, `Budget::Limited`, `Accounting::Local`, `OwnedBudget::ledger()`. No swap or replacement in the product |
| `ConcurrentMemoryBudget` (`src/budget/concurrent.rs`) | `limit`, `used: AtomicUsize`, private | `new` (two cfg variants) | the `compare_exchange` in `reserve` (after the directly verified `admit`) and the `fetch_sub` in `release` | `&self`. Holders: the tokens, `ConcurrentBudget`, `Accounting::Concurrent`, `OwnedConcurrentBudget::ledger()` |
| `Reservation`, `Charge` and the concurrent tokens | `budget`, `bytes`, private, never written | one literal each (`reserve`, `commit`) | none | consumed by `commit`/`retain` (`mem::forget`) or `Drop`. A user `mem::forget` leaks budget and keeps the inequality |
| `OwnedBudget`, `OwnedConcurrentBudget` (`src/budget/owned.rs`) | `inner: Rc<MemoryBudget>` / `Arc<ConcurrentMemoryBudget>`, private | `try_new`, `try_clone` | none | `ledger()`. They are not distinct ledger owners: the ledger words change only through the ledger methods, and the Rc/Arc counters are unit 6 |

`MemoryBudget::release` (`pub(crate)`) is called by `Charge::drop` and by
`Accounting::release`. Seven product sites call `Accounting::release` with a
bare byte count:

- `storage::deallocate` and `storage::reallocate` (the old size);
- `CallRelease::drop` (built only by `pub unsafe fn CallRelease::new`; since
  2026-12-01 only by the safe library function `into_call_parts`);
- `WeakRelease::drop` (`src/shared.rs`, the retired word);
- `Vec::into_std`;
- `BTreeMap::try_append` (two).

The charges they release were retained by `r.commit().retain()` at eight
sites: `storage::allocate_impl`, `storage::reallocate`, the std adoptions of
Box, `Box<[T]>`, VecDeque and Vec, and `BTreeMap::try_append` (two).

### Why the closure does not close

| Transition | Keeps `occupied + available <= limit` |
| --- | --- |
| `new` | establishes it |
| `reserve` | for every word (the kernel admits only `bytes <= available`) |
| `Reservation::commit`, `Reservation::drop` | only if the token's bytes are still reserved |
| `Charge::drop` | only if the charge's bytes are still occupied |
| the seven bare-count releases | only if the calling owner still holds a retained charge of exactly those bytes in that ledger |

The numeric invariant is not inductive on its own; it needs charge ownership.
On the token side, charge ownership is an aggregate over the live tokens. The
existing harness `every_other_owner_transition_preserves_existing_entitlements`
has that one-holder-and-the-rest shape, but `owner_closure.py` closes per-owner
word invariants and has no form for it. On the bare-count side, it is a fact
about the storage owners of units 1, 3, 4, 5 and 6 and of Box: the owner
holds a retained charge of `layout.size()` in the ledger its policy returns.
No closure provides it:

- the Vec, VecDeque, Buffer and wrapper closures run whole methods at
  `T = ()` with `Unmetered`, where nothing is reserved;
- the sized capacity harnesses stub `storage::allocate`, `reallocate` and
  `deallocate`, so the ledger is not reached;
- Box, the hash table, the B-tree and the shared allocations have no closure.

A closure of the pairing would need `Budget::Limited` and sized elements at
every storage site of those owners. That is beyond the approved
instantiations.

For the concurrent ledger, the same holds and interleavings add to it. Loom is
execution evidence over the explored schedules and is not counted. All
orderings are `Relaxed`, and each method makes at most one successful RMW, so
the documented `core` behaviour gives the per-RMW effect. That a released byte
count is still owned is a library invariant, not the `core-semantics` trust
item.

### Contracts: none moved

All 15 stay `premise-stated-not-proved`:

- the four `ledger_*`, `allocation_credit`, `commit`, `cancel` and `release`
  need charge ownership;
- `reallocation_credit`, `released_credit` and `transferred_credit` need
  `owns(l, c)`, the storage owner's retained charge;
- `concurrent_commit_preserves_tokens` needs charge ownership of the
  concurrent ledger;
- `reserved`, `reserve` and the Kani row need the numeric invariant, which is
  not closed without charge ownership.

No approved rule applies:

- `instantiated-kani` and rules A and C need a closed owner. The
  `instantiated-kani` row check also asks for a function of an owner generic
  in its element, which `MemoryBudget` is not.
- Rule D is a one-site table.
- `trust-boundary` needs the whole premise to be one fixed item.

### Not done

Stopped before:

- closure harnesses for the ledger owners and their deliberate-defect
  controls;
- `OWNERS` entries in `scripts/owner_closure.py`;
- any status move and its unit-test controls;
- the checks of the task. None was needed: no committed file other than this
  document changed.

No machine-code comparison was made, because no product file changed.

### Row counts

`counts.py` against `b58e17d` (local copy
`target/verification/i16/unit2/counts/counts.py`, the bindings on disk):
identical, as no script or binding changed.

| Disposition | `b58e17d` | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 105 |
| instantiated-kani | 38 | 38 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 1 | 1 |
| premise-stated-not-proved | 977 | 977 |
| unproved | 7 | 7 |
| total | 1,181 | 1,181 |

The 7 unproved rows are the bindings-only artifact. One of them,
`direct:budget-admit` in `src/budget/admission.rs`, is outside unit 2's 15
contracts. It counts as unproved here because the direct-Verus summary on
disk is a partial run. The certificate itself was not run.

### VeriFast probe, auxiliary, no disposition change

On owner request, VeriFast was tried for charge ownership
([`docs/verification/verifast.md`](verification/verifast.md#budget-ledger-probe-issue-16-unit-2),
subset crate `tools/verifast/proofs/budget/`). It is supplementary evidence:
no row, contract or status in `premise_status.py` or the certificate moved,
and no product file changed (`git diff 82811c0 -- src` is empty).

| Step | Result |
| --- | --- |
| Local ledger | Verified for every word (LP64): `MemoryBudget`, `Reservation`, `Charge` get semantic types whose ledger holds `occupied + available <= limit` and ghost fractions standing for the reserved and charged bytes; `reserve`, `commit`, cancel, `retain`, `Drop for Charge` and the bare-count `release` (made `unsafe` on the verified side, precondition: a held charge of exactly those bytes) preserve it, and the tokens outside the ledger hold exactly the reserved and occupied bytes |
| One bare-count site | Stopped: all seven sites go through `Accounting::release(self: Accounting<'a>, ..)`, and VeriFast 26.10 cannot specify a function with a parameter of an enum type with a lifetime argument. A non-product harness shows `commit`, `retain`, bare `release` at the `MemoryBudget` level (for `'static`) |
| Concurrent ledger | Not attempted; the shipped atomic specs require `SeqCst`, the product uses `Relaxed` |
| Controls | 8 of 8 rejected (release without a charge, commit of one extra byte, changed invariant, changed pinned source, and four checks of the structural changes) |

Trusted additions (listed in the VeriFast document): `Cell` specs, a
weakened `mem::forget`, `upcast_usize`, and the aliasing axiom
`shared_ref_param_initialized`. The owner half of charge ownership (each
bare-count site holds a retained charge of its bytes) stays unproved, so the
decisions below are unchanged.

### Verus ghost-state probe

On owner request (2026-11-29), under rule F, Verus was tried for charge
ownership on the real source: a tracked token per charge in the local
`MemoryBudget` ledger (step 1), then one owner chain through
`storage::deallocate` (step 2). Stopped at step 1. No product file, script,
binding or status changed (`git diff d76dab5 -- src scripts` is empty), so no
machine-code comparison was needed and none was made. Verus
0.2026.11.02.8bf68ee, Z3 4.16.0, Rust 1.95.0.

| Step | Result |
| --- | --- |
| 1. Ledger with tracked tokens on `src/budget.rs` | Stopped: Verus cannot read or write `core::cell::Cell` soundly, see below. No ghost field was added |
| 2. `storage::deallocate` and one owner | Not attempted (step 1 failed). What `Accounting<'_>` needs in Verus was not tested |
| 3. Extension assessment | Not attempted |
| 4. Controls | Not applicable: nothing was proved. The probe outcomes below are themselves checked results |

**What blocks step 1.** The ledger words are `Cell<usize>` and every
transition reads and writes them through `&self`. In a copy of the tree with
only `#[cfg_attr(verus_keep_ghost, verus_verify)]` on `MemoryBudget::release`,
Verus (run like the `local-budget` target) reports `core::cell::Cell` and
`Cell::get`/`Cell::set` as unsupported and suggests an
`external_type_specification` and `assume_specification`s. vstd has no Cell
specification (its cells are `PCell` and `InvCell`, which need a tracked
permission). In Verus a shared reference is an immutable value, so no
`assume_specification` of `Cell::get`/`set` can track the content. Four
minimal crates (local, `target/verification/i16/unit2/verus-probe/cells/`):

| Probe | Trusted specification of `Cell` | Verus result |
| --- | --- | --- |
| C1 | opaque type, `get` and `set` with no `ensures` | sound, but `release` fails: `precondition not satisfied` for `retire`'s `bytes <= current` (2 verified, 1 error). No ledger fact can reach a read value |
| C2 | `get` with an added `Tracked<&Perm>` parameter, so that a ghost permission states the content | refused: `assume_specification requires function type signature to match ... exactly` |
| C3 | `get ensures r == content(*c)` (uninterpreted view), `set` with no `ensures` | verifies `ensures a == b` for `a = c.get(); c.set(other); b = c.get()`; the compiled binary prints `a=0 b=1`. Unsound |
| C4 | C3 plus `set ensures content(*c) == v` | verifies `ensures false` (1 verified, 0 errors). Unsound |

So a ghost ledger over the real `Cell` fields has nothing to stand on: the only
sound specification (C1) gives no value, and every specification that gives
one is either refused (C2) or unsound (C3, C4). Rule F allows ghost fields and
parameters, but a permission must be passed to `Cell::get` and `Cell::set`
themselves, which `assume_specification` does not allow. Making the ledger
words a type with a permission (vstd `PCell`, or a crate type whose methods
take a tracked permission under `verus_keep_ghost`) changes the type of the
fields in every build, which rule F does not permit; an `external_body`
wrapper is refused by `--no-cheating` in the product crate, and
`tools/direct-verus/std-specs.rs` admits only checked `assume_specification`
entries. Each of these would need a new owner decision.

Runs (local, raw outputs under `target/verification/i16/unit2/verus-probe/`):
the unchanged `local-budget` target as a baseline (PASS, 301 obligations,
26 s); the real-tree attempt (`out/a1-release-verify`, 3 s); C1 to C4 (each
under 5 s). Nothing timed out.

What could be reclassified: nothing. All 15 unit 2 contracts stay
`premise-stated-not-proved`.

### Ledger cell wrapper

Under the owner approval of 2026-11-29 ("Ledger cell wrapper" under Rule).
Verus 0.2026.11.02.8bf68ee, Z3 4.16.0, Rust 1.95.0.

**Step 1: the wrapper alone, no Verus specification.** `src/budget/ledger_cell.rs`
(new) holds `LedgerCell(Cell<usize>)`, `#[repr(transparent)]`, with
`#[inline]` `const fn new`, `get`, `set` and an `#[inline]` `Debug::fmt` that
calls the inner `Cell`'s `Debug`. In `src/budget.rs` the import
`use core::cell::Cell;` becomes `mod ledger_cell; use ledger_cell::LedgerCell;`,
the two field types become `LedgerCell` and the two constructor expressions
`LedgerCell::new(0)` and `LedgerCell::new(limit)`; every `get`/`set` call site is
unchanged text. `src/budget_proofs.rs` (Kani fixture, `cfg(all(kani,
jzap_loop_contracts))`) builds the fixture with `LedgerCell::new` instead of
`Cell::new`; that file is compiled only by Kani, which was not run in
this step.

Two first drafts were measured and replaced; each changed bytes without
changing any instruction:

| Draft | Result (same directory as the base build) |
| --- | --- |
| wrapper and its two `impl` blocks inside `src/budget.rs` | 0 differing bodies, but one symbol renamed in `deque`, `binary_heap` and `scratch_slice`: `_RNvMs8_...Accounting7reserve` became `_RNvMsa_...` (the v0 impl-block index of the `budget` module shifts by two; the demangled name `<jzap::budget::Accounting>::reserve` is the same). `binary_heap` placed that function at another address (call displacements and later functions moved, `.eh_frame` changed); `deque` reordered GOT slots |
| wrapper in a child module, `Debug::fmt` without `#[inline]` | no symbol renamed; `jzap-throughput-analysis`, `string`, `binary_heap`, `scratch_slice` byte-identical; `deque` 0 differing bodies but GOT slots and the symbol-table order changed (`core::fmt::builders::DebugStruct::{field,finish}` are resolved from another object) |
| wrapper in a child module, `#[inline]` `Debug::fmt` (committed) | all five byte-identical, see below |

Machine code of the committed form (`RUSTFLAGS="-C symbol-mangling-version=v0"`,
`cargo build --release --bin deque --bin jzap-throughput-analysis --bin string
--bin binary_heap --bin scratch_slice` in `tools/throughput-analysis`; base
`git archive 72c1872` in `/home/user/cgC/w`, this tree in `/home/user/cgD/w`):

| Executable | Bodies | Differing | One build only | New source built in the base directory vs base | Clean rebuild, same directory |
| --- | ---: | ---: | ---: | --- | --- |
| `deque` | 691 | 0 | 0 | byte-identical | byte-identical |
| `jzap-throughput-analysis` | 834 | 0 | 0 | byte-identical | byte-identical |
| `string` | 706 | 0 | 0 | byte-identical | byte-identical |
| `binary_heap` | 645 | 0 | 0 | byte-identical | byte-identical |
| `scratch_slice` | 573 | 0 | 0 | byte-identical | byte-identical |

The base in its own directory was also rebuilt incrementally after the draft
and is byte-identical to its first build. Across the two directories the raw
v0 symbols differ only in the crate disambiguator hashes (Cargo derives them
from the package path), as for every earlier comparison; the demangled names
and normalized bodies are equal, and the same new source built in the base
directory is byte-identical to the base. No symbol is renamed and no
`LedgerCell` symbol exists in any of the five executables.

`MemoryBudget` is unchanged as seen from outside: a program printing `{:?}`
and `{:#?}` after `new`, `reserve`, `commit` and drop, `size_of` (24),
`align_of` (8) and the auto traits (`Send` yes, `Sync` no, `Unpin` yes,
`UnwindSafe` yes, `RefUnwindSafe` no) prints identical output against
`72c1872` and against this tree. `tests/auto_traits.rs` (`facts!(MemoryBudget)
== (true, false)`) passes.

Checks: `bash scripts/verify.sh` (quick: runner, format, `cargo test
--all-features` 462 passed, clippy `--all-features` and
`--no-default-features` with `-D warnings`): PASS, 4 min 19 s. `cargo test
--locked --offline` (default features, which are `alloc`): 450 passed, 0
failed. `cargo build` default, `--no-default-features --features alloc` and
`--no-default-features`: built.

**Scanner consequence, not resolved.** The state-site scanner
(`caller_bindings.inventory`) sees the change: the constructor field rows of
`MemoryBudget::new` now read `LedgerCell :: new (0)` and
`LedgerCell :: new (limit)`, and `src/budget/ledger_cell.rs` adds one
`protocol_method` row (`self . 0 . set (value)` in `LedgerCell::set`) and four
body rows; the other 105 budget rows are unchanged. `caller_bindings.check`
pins `occupied='Cell::new(0)'` and `available='Cell::new(limit)'` in its
factory table and asserts that every `protocol_method` row has an entry in its
accounting table, so by reading the code the source certificate refuses this
tree (`unbound accounting call` for `('src/budget/ledger_cell.rs', 'set')`)
until the two tables are updated. The certificate was not run. No binding
table was changed: binding the forwarding store to a contract, or exempting
it, is a decision for the owner.

**Step 2: the Verus specification. Stopped before touching the product.**
Minimal crates (local, `target/verification/i16/unit2/cellwrap/verus/`, each
built as a plain library with `rustc` too, so the cfg-off form compiles) first
checked the pieces the ledger needs:

| Probe | What it checks | Verus result |
| --- | --- | --- |
| V2 | The wrapper: under `verus_keep_ghost` only, `LedgerCell` holds a vstd `PCell<usize>` and its `get`/`set` declare `with Tracked(perm)` (attribute `verus_spec`); an attribute-style caller passes the permission with `#[cfg(verus_keep_ghost)] proof_with!(..)` before an unchanged call text. Without the cfg it is `Cell<usize>` with plain `get`/`set` | 3 verified, 0 errors (0.9 s) |
| V2F | V2 with `assert(false)` in the caller | 2 verified, 1 error (`assertion failed`) |
| V2W | V2: read `a`, `set(a + 1)`, read `b`, `assert(a == b)` (the C3 unsoundness) | 2 verified, 1 error (`assertion failed`) |
| V3 | An attribute-style `impl Drop` for a token with a tracked ghost field | refused: "a `Drop` implementation must be marked `opens_invariants none`" (and, once marked, `no_unwind`) |
| V4 | `Drop` marked `opens_invariants none no_unwind` calling a `no_unwind` `release` that opens a `LocalInvariant` holding the ledger state | refused: "callee may open invariants that caller cannot" (1 verified, 1 error) |
| V5 | `Drop` with a ghost parameter (`verus_spec(with Tracked(g): Tracked<&mut LedgerGhost> ..)`) | refused by the compiler: "method `_VERUS_VERIFIED_drop` is not a member of trait `Drop`" |

So the wrapper part works and V2F/V2W show the permission form does not prove
`false` or the C3 equality. In this form the trusted fact of the approval is
the correspondence of the two cfg forms of `LedgerCell` (`Cell::new`/`get`/`set`
in real builds, `PCell::new`/`borrow`/`replace` with the permission in the
Verus build); vstd's `PCell` specifications are trusted as part of vstd.

The ledger does not close in this form. Every ledger method takes `&self`, so
the permissions of the two words and the token authority must reach each
method either as a tracked argument (`with`) or from a `LocalInvariant` kept
in a ghost field of `MemoryBudget` and opened inside the method. `Charge::drop`
(`self.budget.release(self.bytes)`) and `Reservation::drop` (the `available`
store) write the ledger, and Verus admits neither route for a `Drop` impl:
it cannot take a ghost parameter (V5) and must be `opens_invariants none`, so
it cannot call a method that opens the ledger invariant (V3, V4). Opening the
invariant around the stores would also change the method bodies (an
`open_local_invariant!` block around exec code), which rule F does not allow.
The first blocker is therefore the two `Drop` impls, which are exactly the
`ledger_cancel` rows and the end of every charge.

Not done, as a consequence: no Verus specification, ghost field or
`proof_with!` was added to `src/`; the ledger predicate and the tracked
charge tokens (`occupied` as the sum of the live charges, the property of the
VeriFast probe) were not written on the real source; `scripts/verify_direct_verus.py`
was not changed or run; `storage::deallocate` and the owner chain (and what
`Accounting<'_>` needs) were not attempted; the ledger controls (release
without a charge, release of one extra byte, a changed invariant, a changed
pinned source) were not run, as nothing was proved. A second identity check
was not needed, since `src/` did not change after step 1.

What could be reclassified: nothing. All 15 unit 2 contracts stay
`premise-stated-not-proved`; no status, binding or script changed.

Options that would need an owner decision: (a) leave the two `Drop` impls
outside the Verus proof and thread the ledger state as a ghost argument
through the other ledger methods and their callers, so that `ledger_reserve`,
`ledger_commit` and `ledger_release` could be proved while `ledger_cancel`
and the drop of a charge stay stated; (b) a trusted specification of the two
`Drop` bodies, which `--no-cheating` refuses in the product crate and which
would be a new trust item; (c) stop unit 2 here.

### Ledger proof with pinned Drop bodies

Owner direction of 2026-11-29 ("드롭에 있는 부분만 명세로 작성해서 증명에
주입하면안됨?? ... 해싱해서 바뀌면 기계검사 알림오게하고"): leave the two `Drop`
bodies unverified, verify a model of each whose executable statements are the
`Drop` body token for token, pin both by hash, and verify the other ledger
methods directly with ghost (`with`) arguments under `verus_keep_ghost`.
Verus 0.2026.11.02.8bf68ee, Z3 4.16.0, Rust 1.95.0.

Stopped at the first blocker: under `--no-cheating` the pinned Verus refuses
every function that declares a ghost `with` argument. Nothing was committed
to `src/`, `scripts/` or `tools/`: the work-in-progress tree was saved under
`target/verification/i16/unit2/pinned/` (local, `wip.patch`, sha256
`0e0f116d...`) and the files were restored, so `git diff 319b5c4 -- src scripts
tools` is empty and no machine-code comparison was needed or made. The
restored tree's `local-budget` target passes with `--no-cheating` (301
obligations, 13 s).

| Step | Result |
| --- | --- |
| 1. Ledger methods with ghost `with` arguments, `LedgerCell` with a vstd `PCell` permission under `verus_keep_ghost` | Written (not committed); verifies only without `--no-cheating`, see below |
| 2. Models of the two `Drop` bodies | Written (not committed); same |
| 3. Hash pin (scanner table, controls) | Not written: nothing to pin while the models do not verify under `--no-cheating` |
| 4. Binding tables for the wrapper (`caller_bindings.py`) and the certificate run | Not done (stopped at step 1); the scanner consequence of the wrapper reported under "Ledger cell wrapper" is unchanged |
| 5. `storage::deallocate` and one owner | Not attempted |

**The blocker.** In attribute mode, a function with `#[verus_spec(with
Tracked(x): ..)]` is expanded into a verified copy (`_VERUS_VERIFIED_f`, with
the ghost parameters) and a copy under the original name for unverified
callers, which the macro marks `external_body` with `requires false` and a
`panic!` body. `--no-cheating` rejects every `external_body`. Minimal
reproduction (`probe/q1.rs`): one function with a `with` argument and one
verified caller verifies (2 verified, 0 errors) without `--no-cheating`, and
fails with "`external_body`/`assume_specification` not allowed with
`--no-cheating`" at the callee with it. On the work-in-progress tree the
`local-budget` command with `--no-cheating` stops with a VIR error before
verifying (13 errors: one per function with a `with` clause, 12 sites:
`LedgerCell::new`, `get`, `set`, `occupied`, `reserved`, `available`,
`reserve`, `release`, `Reservation::commit`, the model of `new`, the two
`Drop` models). A ghost argument given as a real `Tracked` parameter (as
vstd's `PCell::borrow` takes it) has no such copy. Rust 1.95 accepts
`#[cfg(verus_keep_ghost)]` on a parameter and on a call argument
(`probe/s2.rs` compiles), but then every caller in the crate, the unverified
ones included (`Accounting::release`, the storage functions and the two
`Drop` bodies), would pass the argument under the cfg, which changes the text
of those callers and of the `Drop` bodies; whether Verus accepts such a
parameter in attribute mode under `--no-cheating` was not tried. The ledger
methods take `&self`, so the ghost state cannot travel in a field either.
Every route therefore needs an owner decision.

**What the work-in-progress proof shows, outside the acceptance mode.** Run
with the same `local-budget` command but without `--no-cheating`
(`dvnc.py`, local), the whole crate verifies: 327 verified, 0 errors (9 s; the
unchanged tree has 301). This is not a pass and moves nothing; it shows that
the specification closes once the `with` copies are admitted:

- `LedgerGhost` (verification-only file `src/budget/ledger_ghost.rs` in the
  patch) holds the two `PointsTo<usize>` permissions and two vstd
  `GhostMapAuth<nat, usize>` authorities, `pending` and `charged`; a token
  is a `GhostPointsTo<nat, usize>` of one entry (obtainable only by an insert
  into the authority). `MemoryBudget::wf(g)`: the permissions are those of
  the two words, `occupied == sum(charged)` and
  `limit == occupied + available + sum(pending)`, hence
  `occupied + available <= limit`.
- `reserve` returns a pending token of exactly `bytes` (on `Ok`) and leaves
  the ledger unchanged on `Err`; `commit` consumes the reservation token and
  returns a charge token of the same bytes; `release` requires a charge
  token of exactly `bytes` and consumes it; the getters return
  `sum(charged)`, `sum(pending)` and the available word. Each keeps `wf`.
- The two `Drop` models: `Reservation` cancel consumes the reservation token
  and credits exactly its bytes to `available`; `Charge` drop consumes the
  charge token through `release`. The model bodies are the `Drop` bodies
  with only `#[verus_spec(with ..)]` call attributes and `proof!` blocks
  added.

Two further tool facts surfaced and were handled in the patch; both would be
part of any later design:

- *`const fn` with ghost arguments.* `MemoryBudget::new` and
  `LedgerCell::new` are `const fn`. This Verus version compiles a ghost
  return value of a `const fn` incorrectly (the erased copy keeps the tuple
  return type, E0308), and it does not erase a nested
  `cfg_attr(verus_keep_ghost, verus_spec(with ..))` call attribute in the
  erased copy of a `const fn` (E0425 on the ghost name). The patch passes the
  permissions out through a tracked `&mut` slot and verifies a model of the
  body of `MemoryBudget::new` like the two `Drop` bodies. That would be a
  third pinned body, beyond the owner direction (which named the `Drop`
  bodies only); it needs owner approval before it is used.
- *`core::mem::forget`.* `commit` and `retain` call it; vstd has no
  specification. The patch adds a source-checked `assume_specification` with
  no postcondition to `tools/direct-verus/std-specs.rs` (and its entry in
  `scripts/verus_std_specs.py`, bound to the Rust 1.95 core declaration and
  its documentation line "without running its destructor"). It is a new
  trusted entry of the existing kind.

Controls on the work-in-progress proof, run in the same mode (without
`--no-cheating`; each edit restored after its run; `controls.py`, local):

| Control | Result |
| --- | --- |
| `release` without the charge-token precondition | rejected (326 verified, 1 error) |
| `Charge` drop model releases `bytes + 1` | rejected (326, 1) |
| `Reservation` cancel model credits `bytes + 1` | rejected (326, 1) |
| changed invariant (`limit == occupied + available`) | rejected (323, 4) |
| `ensures false` added to the `Charge` drop model | rejected (326, 1) |
| `commit` records the new token as pending instead of charged | rejected (326, 1) |
| changed `Drop` body, changed model body, changed pin (hash) | not run: no scanner was written |

The trusted items the design would add, none of which is in effect:

- the injected `Drop` facts: each `Drop` body is the pinned text; Rust runs
  `drop` at most once per value, with its fields intact, and not after
  `mem::forget` (compiler item "the compiler, `core` and `alloc` behave as
  documented"); so the verified model's specification stands for the `Drop`.
  It is a new item: rule D pins one guarded store in a parsed function body,
  and its text does not cover a pinned `Drop` body and model;
- the correspondence of the two cfg forms of `LedgerCell` (the trusted fact
  of the ledger cell wrapper approval) and vstd's `PCell` and `GhostMapAuth`
  specifications (vstd);
- the `mem::forget` entry above;
- if used, the pinned body of `MemoryBudget::new`.

What could be reclassified: nothing in this step. Had the proof passed under
`--no-cheating` with the pins, `ledger_reserve`, `ledger_commit`,
`ledger_cancel` and `ledger_release` (their `wf` and token premises),
`reserved`, `reserve`, `commit`, `cancel` and `release` (the numeric
invariant inside `wf`) and the Kani row's assumed invariant would have their
premises proved for the local ledger, under the basis `direct-source` for the
directly verified methods and a new pinned-model basis (not rule D) for the
cancel and charge-drop rows; `allocation_credit`, `reallocation_credit`,
`released_credit` and `transferred_credit` would still need the storage
owner's retained charge (`owns(l, c)`), and `concurrent_commit_preserves_tokens`
the concurrent ledger. No status was changed.

Options that would need an owner decision: (a) accept, for this target only,
the macro-generated `external_body` copies of `with` functions, checked by a
scanner that every `external_body` in the expanded crate is such a copy
(`requires false`, `panic!` body, a verified `_VERUS_VERIFIED_` sibling), which
means running it without `--no-cheating`; (b) real ghost parameters under
`#[cfg(verus_keep_ghost)]` with cfg-only arguments at every caller, including
the two `Drop` bodies (cfg-only text in those bodies and in the unverified
callers; not tried in Verus); (c) a newer Verus, if it verifies `with`
functions under `--no-cheating` (not checked; the version is pinned); (d) stop
the ledger proof here.

Runs (raw outputs local under `target/verification/i16/unit2/pinned/`):
probes `probe/p1.rs` to `p9.rs`, `q1.rs` (each under 3 s), `s1.rs` and
`s2.rs` (plain rustc 1.95); the
work-in-progress `local-budget` runs `dv1` to `dv5` (`--no-cheating`:
compile errors while the patch was adjusted (vstd path, the `const fn` forms),
the missing `mem::forget` specification, then the `external_body` refusal), `nc1`, `nc2` (without `--no-cheating`; `nc2` 327 verified, 0
errors), `nc3` (`--no-cheating`, 13 errors); the six controls (57 s in all);
the restored-tree baseline (`--no-cheating`, PASS, 301). Nothing timed out.

### Ledger proof with real ghost parameters

Owner decisions of 2026-11-29 ("일단 b로 하고 그래도 안되는건 내가말한대로
정확히 신뢰함수를 관리하게 해서 해소해", "do (b) first, and resolve what
still fails by managing the trusted functions exactly as I said"): (1) replace
the `verus_spec(with ..)` ghost arguments by real ghost parameters that exist
only under `#[cfg(verus_keep_ghost)]`, with cfg-only arguments at every call
site (rule F); (2) whatever still cannot pass `--no-cheating` goes through an
exact pinned list of trusted functions extracted from the Verus VIR log; (3)
the two `Drop` bodies stay pinned models, and a pinned model of
`MemoryBudget::new` is not approved; (4) bind the ledger cell wrapper rows in
the binding tables and run the certificate; (5) only if the ledger closes,
attempt `storage::deallocate` and one owner. Verus 0.2026.11.02.8bf68ee,
Z3 4.16.0, Rust 1.95.0.

| Step | Result |
| --- | --- |
| 1. Real ghost parameters (option b) | Done. The ledger and both `Drop` models verify under `--no-cheating` with the unchanged `scripts/verify_direct_verus.py --target local-budget` command: PASS, 330 obligations (301 before). All 33 direct targets pass, each with `--no-cheating` |
| 2. Pinned list of trusted functions | Not needed: after step 1 nothing in the crate needs `external_body`, `assume` or `admit`, and `--no-cheating` refuses all three. No VIR checker was written; no pinned list exists |
| 3. `Drop` models, hash-pinned | Done: `scripts/pinned_drop.py`, run by the `local-budget` target before Verus. `MemoryBudget::new` is verified directly; no model of it exists |
| 4. Wrapper and ghost-argument bindings, certificate | Done; counts under "Certificate" below |
| 5. `storage::deallocate` and one owner | Attempted on a copy of the tree; stopped at the first blocker, `Accounting<'_>` (below). Nothing of it was committed |

**Form of the ghost parameters.** Probes (local,
`target/verification/i16/unit2/optb/probe/`):

| Probe | What it checks | Result |
| --- | --- | --- |
| B1 | a parameter `#[cfg(verus_keep_ghost)] g: Tracked<Ghost<nat>>` and a call argument `Tracked(Ghost(3nat))` in attribute-style code | refused by the compiler: `Tracked(..)` and `Ghost(..)` constructors exist only inside `verus!` |
| B2 | the parameter as a pattern `Tracked(g): Tracked<&mut _>` | refused the same way (the attribute macros do not rewrite parameter patterns) |
| B3 | a parameter `#[cfg(verus_keep_ghost)] g: &mut Tracked<Ghost<nat>>`, updated in `proof!`, a verified caller passing `g` on, a `verus!` caller, and an unverified caller passing `&mut Tracked::assume_new()` | 3 verified, 0 errors, with and without `--no-cheating`; plain rustc compiles the cfg-off form |
| C1 | a free `const fn` with such a parameter calling a `verus!` `const fn` over `PCell` | 2 verified, 0 errors under `--no-cheating`. A verified function calling `Tracked::assume_new()` is refused ("`assume_new` is not supported") |
| C2 | the same as an associated `const fn` with `verus_verify` on the method | refused by the compiler: the generated proxy names the function unqualified (`cannot find function mk`) |
| C3 | C2 with `verus_verify` on the `impl` block instead (the form `Checked::new` and `LengthLimit::new` already use) | 2 verified, 0 errors under `--no-cheating` |
| X1 | vstd `PointsTo::is_exclusive` | proves two live permissions have different cell identities |
| N1 | `assume(false)` and `admit()` in proof code | both refused by `--no-cheating` |

So every ghost value is an ordinary exec parameter of type `&Tracked<_>`,
`&mut Tracked<_>` or `Tracked<_>`, present only under the cfg; a verified
caller passes its own parameter on, and the ghost state is created and
consumed inside `proof!` blocks. No `verus_spec(with ..)` is left, so the
macro generates no `external_body` copy.

**What changed in the product source** (`03819df`; every addition is
compiled only under `cfg(verus_keep_ghost)` or `cfg_attr(verus_keep_ghost, ..)`):

- `src/budget.rs`: `#[cfg_attr(verus_keep_ghost, verus_verify)]` on
  `MemoryBudget`, `impl MemoryBudget`, `Reservation`, `Reservation::commit`,
  `Charge` and `Charge::retain`; a `verus_spec` (no `with`) on `new`,
  `occupied`, `reserved`, `available`, `reserve`, `release` and `commit`;
  ghost parameters on those seven functions (`new`: the opening slots;
  getters: `&Tracked<LedgerGhost>`; `reserve`: the ledger and an out slot
  for the reservation token; `release`: the ledger and the charge token by
  value; `commit`: the ledger, the reservation token and an out slot for the
  charge token); `proof!` blocks that insert and remove tokens; the ghost
  argument at every call of these functions and of `LedgerCell::get`/`set`;
  a `verus!` block with the ledger predicate `wf`, `fresh`, `open_ledger`,
  `ledger_balance` and the token relations; and the two `Drop` models.
- `src/budget/ledger_cell.rs`: the real-build `LedgerCell` is unchanged and
  now `cfg(not(verus_keep_ghost))`; the Verus build has a `verus!`
  `LedgerCell(PCell<usize>)` whose `new`, `get` and `set` take the opening
  or the ghost ledger and are verified against vstd's `PCell`.
- `src/budget/ledger_ghost.rs` (new, the module is declared only under the
  cfg): `LedgerGhost` (the two word permissions in a map keyed by cell
  identity, two `GhostMapAuth` authorities `pending` and `charged`, a key
  counter), `LedgerOpening` and the token lemmas.
- `src/budget/owned.rs`: the ghost argument at the six calls of
  `OwnedBudget` into the ledger, and a cfg-only `use vstd::prelude::*`.

The unverified callers in the crate (`Accounting::reserve`,
`Accounting::release`, `AccountingReservation::commit`, the five
`OwnedBudget` forwarders and the two `Drop` bodies: 11 calls, 17 ghost
arguments) pass `Tracked::assume_new()` under the cfg. They are not verified,
so their premises stay stated; Verus refuses `assume_new` in verified code
(control below), so a verified caller can only pass ghost state it holds.

**What is proved, under `--no-cheating`, on the product source.**
`MemoryBudget::wf(g)`: the permissions in `g` are those of the two words,
`occupied == sum(charged)` and `limit == occupied + available +
sum(pending)` (hence `occupied + available <= limit`). `new` hands out the
two permissions (`fresh`), from which the proof function `open_ledger` builds
a ledger with `wf` and empty token maps. `reserve` returns a reservation
token of exactly `bytes` on `Ok` and leaves the ledger unchanged on `Err`;
`commit` consumes the reservation token and returns a charge token of the
same bytes; `release` requires a charge token of exactly `bytes` and consumes
it; the getters return `sum(charged)`, `sum(pending)` and the available word.
Each keeps `wf`. The `Reservation` cancel model consumes the reservation
token and credits exactly its bytes; the `Charge` drop model consumes the
charge token through `release`. `tools/direct-verus/budget-ledger-client.rs`
(included by the `local-budget` composition) is a verified caller that opens
a budget, reserves, commits, drops the charge through its model, and cancels
a second reservation through the other model, asserting the getter values
after each step.

**The pinned `Drop` models.** `scripts/pinned_drop.py` (run by
`verify_direct_verus.run_target` for `local-budget`, its result recorded in
the target's summary row) requires, for `Reservation` and `Charge`: the
`fn drop` item and the model `impl` block (specification included) equal to
pinned SHA-256 values; with every `#[cfg(verus_keep_ghost)]` argument and
`#[cfg(verus_keep_ghost)] proof! { .. }` statement removed, the two bodies
equal token for token (`self.budget.available.set(budget_numeric::credit(
self.budget.available.get(), self.bytes))` and
`self.budget.release(self.bytes)`, which are also the `235afee` bodies); the
`Drop` ghost arguments only `Tracked::assume_new()` forms; and no
`assume_new`, `external`, `admit` or `assume(` in the model. Four tests in
`scripts/test_verify.py` (`PinnedDropTests`) check it on the repository and
refuse a changed `Drop` body, a changed model, a model with `assume_new`, a
second `Drop` impl, a changed body with an updated hash, and a changed pin.

**Trusted items** this proof adds (none of them a basis):

- the `Drop` facts approved with the pinned models: each `Drop` body is the
  pinned text, and Rust runs `drop` at most once per value, with its fields
  intact, and not after `mem::forget` (compiler item);
- the correspondence of the two cfg forms of `LedgerCell` (the trusted fact
  of the ledger cell wrapper approval): `Cell::new`/`get`/`set` behave as
  `PCell::new`/`borrow`/`replace` with the permission;
- vstd's `PCell`, `PointsTo::is_exclusive`, `GhostMapAuth` and tracked `Map`
  specifications (vstd);
- a new `assume_specification` of `core::mem::forget` in
  `tools/direct-verus/std-specs.rs` with no postcondition, bound by
  `scripts/verus_std_specs.py` to the Rust 1.95 declaration
  `pub const fn forget<T>(t: T)` and its documentation line "without running
  its destructor". `commit` and `retain` call it. It is an entry of the
  existing checked kind, outside the product crate. Approved by the owner on
  2026-11-30.
- added later, for `storage::deallocate` ("`storage::deallocate` over trusted
  std entries" below), five entries of the same checked kind in
  `tools/direct-verus/std-specs.rs`, each bound by `scripts/verus_std_specs.py`
  to its Rust 1.95 declaration and documentation line: the opaque
  `external_type_specification`s of `core::alloc::Layout` ("Layout of a block
  of memory.") and `core::ptr::NonNull<T>` ("`*mut T` but non-zero and
  [covariant]."), with no field, view or invariant stated; `Layout::size`
  ("The minimum size in bytes for a memory block of this layout.") with the
  one postcondition `r == layout_size(*layout)`, where `layout_size` is an
  uninterpreted spec function (the result is a function of the layout value
  and nothing more is stated); `NonNull::<T>::as_ptr` ("Acquires the
  underlying `*mut` pointer.") with no postcondition; and
  `alloc::alloc::dealloc` ("Deallocates memory with the global allocator.")
  with no precondition and no postcondition, so the allocation ownership of
  its documented safety contract is not checked by Verus and stays the Rust
  `unsafe` contract of the caller. Approved by the owner on 2026-11-30.

**Machine code.** Product files touched: `src/budget.rs`,
`src/budget/ledger_cell.rs`, `src/budget/owned.rs` and the new
`src/budget/ledger_ghost.rs`. `RUSTFLAGS="-C symbol-mangling-version=v0"`,
`cargo build --release --locked --offline` of the five executables in
`tools/throughput-analysis`; base `git archive 235afee` in
`/home/user/cgC/w`, this tree in `/home/user/cgD/w`:

| Executable | Bodies | Differing | New source built in the base directory vs base | Base rebuilt after restoring its source |
| --- | ---: | ---: | --- | --- |
| `deque` | 691 | 0 | byte-identical | byte-identical |
| `jzap-throughput-analysis` | 834 | 0 | byte-identical | byte-identical |
| `string` | 706 | 0 | byte-identical | byte-identical |
| `binary_heap` | 645 | 0 | byte-identical | byte-identical |
| `scratch_slice` | 573 | 0 | byte-identical | byte-identical |

No function exists in only one build. Normal builds: `cargo build` default,
`--no-default-features --features alloc`, `--no-default-features` and
`--all-features` built; `cargo test --locked --offline` (default) 450
passed, 0 failed; `bash scripts/verify.sh` quick PASS (runner 81 tests,
format, `cargo test --all-features` 462 passed, both clippy runs), 4 min 12 s.

**Controls**, under the final configuration (the `local-budget` command
with `--no-cheating`, then `pinned_drop.check`; each edit restored after its
run; local `target/verification/i16/unit2/optb/controls.py`):

| Control | Verus (`--no-cheating`) | `pinned_drop` | Rejected |
| --- | --- | --- | --- |
| `release` without the charge-token precondition | 1 error (precondition not satisfied) | accepted | yes |
| `release` credits `bytes + 1` | 1 error | accepted | yes |
| cancel model credits `bytes + 1` | 1 error (postcondition) | rejected (model changed) | yes |
| changed invariant (`limit == occupied + available`) | 5 errors | accepted | yes |
| `ensures false` on the `Charge` drop model | 1 error (postcondition) | rejected (model changed) | yes |
| `commit` records the new token as pending instead of charged | 1 error (postcondition) | accepted | yes |
| changed `Drop` body (`self.bytes + 1` in the `Reservation` drop) | passes (the `Drop` is not verified) | rejected (`Drop` body changed) | yes, by the pin |
| changed model body that still verifies (an added `let`) | passes | rejected (model changed) | yes, by the pin |
| changed pin (one `Charge` hash) | passes | rejected | yes, by the pin |
| `Tracked::assume_new()` in verified code (`occupied`) | refused (VIR error: `assume_new` not supported) | accepted | yes |
| `assume(false)` slipped into `release` | refused (`assume`/`admit` not allowed with `--no-cheating`) | accepted | yes |
| `external_body` added to `available` | refused (`external_body` not allowed with `--no-cheating`) | accepted | yes |
| trusted list: macro copy without `requires false`, missing `_VERUS_VERIFIED_` sibling, unrecognized VIR shape | not applicable: no trusted list exists (step 2) | | |

**Scanner and binding consequences.** The state-site scanner reads the
cfg-only arguments as part of the call text. The tables pin them verbatim
rather than stripping them:

- `scripts/caller_bindings.py`: the accounting rows of `reserve`,
  `release`, `commit` and the two `drop` bodies now read with their ghost
  arguments; two new rows for the two `drop_model` calls (bound to
  `ledger_cancel`, like the `Drop` rows); the factory of
  `MemoryBudget::new` now `LedgerCell::new(0, #[cfg(verus_keep_ghost)]
  opening)` and `LedgerCell::new(limit, ..)`; the local admission pin reads
  `self.available(#[cfg(verus_keep_ghost)] g)`.
- `scripts/shared_bindings.py` (which owns every row under `src/budget/`):
  the phase pins of the Accounting and `OwnedBudget` forwarders now include
  the ghost arguments; the five `LedgerCell` body rows (`new`, `get`, `set`
  and the two `Debug` bodies) are pinned and bound to `ledger_release` with
  role `ledger-cell-forwarding` (`ledger_release` is the transition that
  writes both words; every store of the wrapper comes from one of the four
  transitions). Before this step these five rows were not in the phase
  table, so `shared_bindings.check` refused the tree since `fff97e3`, and its
  fallback would have bound them to `concurrent_commit_preserves_tokens`.
  The report under "Ledger cell wrapper" predicted, from reading the code,
  an "unbound accounting call" for the wrapper's `protocol_method` row
  `('src/budget/ledger_cell.rs','set')`; that was wrong: `caller_bindings`
  hands every row under `src/budget/` to `shared_bindings` before its
  accounting table, so the row is covered by the `set` body row above. A
  first version of this step that also listed the row in the accounting
  table was refused by `verify_owner_protocol.py` ("missing accounting
  call") and the entry was removed.
- `scripts/credit_bindings.py`: the pinned `Charge` drop body includes its
  ghost arguments.

No contract was rebound to one without `requires`: every new or moved row is
bound to a stated contract. The auxiliary VeriFast probe
(`tools/verifast/check.py --proof budget`, outside the profiles) now stops at
its pinned line ranges of `src/budget.rs` ("a dropped range must start with
a `#[cfg(..)]` attribute", line 128); its manifest was not updated.

**Certificate.** A fresh local campaign of `scripts/source_certificate.py`
(all stages, `--output target/verification/i16/unit2/optb/cert`) ran
`link-fixture-build`, `source-routing-build`, `budget-native` (the Kani
fixture `src/budget_proofs.rs` compiles and its 4 harnesses pass),
`direct-foundation`, `direct-verus`, `shared`, `string`, `btree`,
`btree-set` and `hash-map`, all exit 0, and stopped at `hash-set` (exit 1).
It is not complete: `hash-set`, `binary-heap`, `deque`, `scratch-slice`,
`owner-protocol`, `native-policy`, `link` and the B+ stages were not run in
the campaign and nothing was assembled.

The `hash-set` failure, and the same failure of `binary-heap` and `deque`
when their stage scripts were then run one by one with the campaign's
commands, is in their mutation controls and not in the product: in a
mutation copy, `cargo` (or `cargo kani`, `cargo miri`) fails while asking
`rustc` for target information, before the crate is read
("failed to run `rustc` to learn about target-specific information"; `rustc -`
receives unrelated diagnostic text on its standard input). It reproduces on
the `235afee` tree with two commands from one Python process: `cargo test`
in one temporary copy, then `cargo metadata` in a second fresh copy (local
`target/verification/i16/unit2/optb/` notes; the cause was not found). The
same commands typed in a shell pass, and the hand-run `disjoint-negated`
control is detected as expected. These three mutation runs are therefore not
passes. Run one by one: `scratch-slice` (with mutations) exit 0, 293 s;
`owner-protocol` (with mutations, the stage that runs
`caller_bindings.check`) exit 0, 1,584 s, after the correction above;
`hash-set`, `binary-heap` and `deque` with `--kani` and without
`--mutations` exit 0 (361 s, 862 s, 192 s), which records their bindings and
Kani harnesses but not their mutation controls.

Row counts, from the certificate's own `obligations` and
`obligation_counts` over these fresh summaries (local
`target/verification/i16/unit2/optb/counts.py`; the earlier column is the
"Row counts" table above, `b58e17d` bindings-only):

| Disposition | `b58e17d` | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 105 | 109 |
| instantiated-kani | 38 | 38 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 1 | 1 |
| premise-stated-not-proved | 977 | 987 |
| unproved | 7 | 0 |
| total | 1,181 | 1,188 |

The 7 new rows are the two `drop_model` accounting calls and the five
`LedgerCell` body rows, all `premise-stated-not-proved`. The 7 earlier
unproved rows were the bindings-only artifact noted there (a partial
direct-Verus summary on disk); with the full direct summary they are, by the
totals, 4 connected and 3 stated. Unit 2's contracts: `ledger_reserve` 3,
`ledger_commit` 3, `ledger_cancel` 4, `ledger_release` 7,
`allocation_credit` 34, `reallocation_credit` 11, `released_credit` 7,
`transferred_credit` 73, `concurrent_commit_preserves_tokens` 17 and the
Kani row 1, all `premise-stated-not-proved`; `reserved`, `reserve`,
`commit`, `cancel` and `release` have no row in this composition (they bind
the `budget_numeric` wrapping sites in the wrapping-memory inventory). The
binding checks no longer refuse the tree because of the wrapper: the
`shared` stage and `owner-protocol` pass.

**Step 5: `storage::deallocate` and one owner, stopped at `Accounting<'_>`.**
On a copy of the tree (local, `target/verification/i16/unit2/optb/s5/`),
`deallocate` got ghost parameters (the ledger and a charge token) and
`verus_verify`, `Accounting::release` the same with the requirement
`self.charged_by(g, token, bytes)` (for `Local(b)`: `b.wf(g)` and a charge
token of `bytes`), and every other caller the cfg-only `assume_new`
arguments. The `local-budget` command then refused the crate before
verifying anything:

1. `Accounting<'_>` cannot be used by Verus: its variant
   `Concurrent(&ConcurrentMemoryBudget)` names a type Verus does not know.
   With `verus_verify` added to `ConcurrentMemoryBudget` (its `AtomicUsize`
   field was accepted), the next refusal is the call
   `Self::Concurrent(b) => b.release(bytes)`:
   `ConcurrentMemoryBudget::release` is not verified, and an
   `assume_specification` of a function of the product crate is refused by
   `--no-cheating`.
2. In `deallocate` itself: `core::alloc::Layout`, `Layout::size`,
   `core::ptr::NonNull`, `NonNull::as_ptr` and `alloc::alloc::dealloc` have
   no vstd specification; each would need an `assume_specification` entry
   in `tools/direct-verus/std-specs.rs` (types through
   `external_type_specification`).

So `Accounting<'_>` needs the concurrent ledger's `release` (and, for the
allocation side, `reserve`, `commit` and `retain`) to be verified or listed,
and the storage boundary needs specifications of `Layout`, `NonNull` and the
global allocator functions. The owner field with a rule-F ghost charge (Vec
or Buffer) was not reached.

**What could be reclassified** (no disposition was changed in
`premise_status.py`):

| Contract | Could move to | Why, or why not |
| --- | --- | --- |
| `ledger_reserve`, `ledger_commit`, `ledger_release` | `direct-source`, for the rows inside `MemoryBudget::reserve`, `Reservation::commit` and `MemoryBudget::release` | Each store site is inside a product function with its own specification, verified under `--no-cheating`; the function's own `requires` (the ledger `wf` and the token) is then a premise of its callers, which are the unverified `Accounting`/`OwnedBudget` forwarders |
| `ledger_cancel` | a pinned-model basis, if the owner names one | The two `Drop` rows are covered by verified models bound by the pin check; this is not one of the six bases |
| `reserved`, `release` (the wrapping sites of `budget_numeric::pending` and `retire`) | `verified-caller` | Their only product callers, `MemoryBudget::reserved` and `MemoryBudget::release`, are verified on the product source and Verus checks the numeric `requires` at each call |
| `reserve` (`budget_numeric::reserve`) | `verified-caller` | Its one product caller, `MemoryBudget::reserve`, is verified |
| `commit`, `cancel` (the wrapping site of `budget_numeric::credit`) | `verified-caller` only with a pinned-model basis | Three of its four product callers (`release` twice, `commit`) are verified; the fourth is the `Reservation` `Drop` body, covered only by its pinned model |
| `kani:budget::panic_proofs::reservation_and_commit_preserve_every_valid_state` | not now | Its assumed invariant is preserved by every verified transition, but the Kani harness is a separate proof that assumes it on entry; the unverified callers fabricate tokens |
| `allocation_credit`, `reallocation_credit`, `released_credit`, `transferred_credit` | no | They need the storage owner's retained charge; step 5 stopped at `Accounting<'_>` |
| `concurrent_commit_preserves_tokens` | no | The concurrent ledger is not part of this proof |

Runs (raw outputs local under `target/verification/i16/unit2/optb/`):
probes B1 to B3, C1 to C3, X1, N1 (each under 5 s); `local-budget` runs `r1`
to `r7` while the source was written (`r3` the first PASS, 329; `r7` with the
client, 330, 14 s); all 33 direct targets (`dv-all`, 6 min 23 s, PASS);
twelve controls (2 min 15 s); machine code (base, new, new in the base
directory, base rebuilt); quick profile 4 min 12 s; `test_verify.py`
81 tests, 3 min 25 s; step 5 probe `s5/a1` to `a3`; the certificate campaign (a first invocation was stopped after 2 h by the
session's background limit inside `direct-foundation` and resumed with
`--resume`, which reruns a step ended by a signal; `direct-foundation`
then took about 2 h 30 min and the campaign ended at `hash-set` after
5 h 50 min in all); the stage scripts run one by one as listed above.
Apart from that stopped invocation nothing timed out.

### Decisions for the owner

1. **Charge ownership.** It is an invariant across owners. Options:
   - (a) A storage-credit closure: each storage owner's invariant would state
     that its `layout.size()` is a retained charge in the ledger of its
     policy, closed at `Budget::Limited` with sized elements at every storage
     site of Box, Vec, Buffer, VecDeque, the hash table, the B-tree and the
     shared allocations. The ledger would also need a closure form for an
     aggregate of live holders. Both are new instantiations or rules.
   - (b) A trust item "a bare-count release releases a charge its caller
     retained". It is not in the fixed list, so this would be a new rule.
   - (c) Leave unit 2 stated.
2. **Rebinding the no-arithmetic concurrent rows.** 10 of the 17
   `concurrent_commit_preserves_tokens` rows do no arithmetic and write no
   ledger word: `same_domain`, `is_metered`, `new` (2), `limit`, `used`,
   `available`, the two `bytes` getters and `ConcurrentBudget::try_clone`.
   Should they be rebound to contracts without `requires`? That would weaken
   what those rows claim.
3. **The `pub unsafe fn` rows.** 10 `transferred_credit` rows sit inside a
   `pub unsafe fn`: `Box::from_raw_parts` (3 fields), `CallRelease::new`
   (2 fields), the two `assume_init`, `Box<T>::from_raw`,
   `Box<str>::from_utf8_unchecked` and `Vec::from_raw_parts`. Should they get
   contracts of their own with the basis `trust-boundary` (item "public unsafe
   caller"), as in unit 9? `Box::from_raw_parts` and `Vec::from_raw_parts` are
   also called by the library. (2026-12-01: `CallRelease::new` was removed;
   its 2 rows are now in the safe library function `into_call_parts`, see
   "Owner decision of 2026-12-01" below.)

### Owner decisions of 2026-11-30

The owner answered "해" ("do it") to five decisions:

| # | Decision | Result |
| --- | --- | --- |
| 1 | Approve the no-postcondition `assume_specification` of `core::mem::forget` (`tools/direct-verus/std-specs.rs`, checked by `scripts/verus_std_specs.py`) | Recorded: approved by the owner on 2026-11-30, in the trusted-items list of "Ledger proof with real ghost parameters" and in the comment of the entry |
| 2 | Reclassify the ledger rows; define a named basis for the hash-pinned `Drop` models | Done: the basis `pinned-drop-model` and the row bases are defined under "Pinned Drop model (approved by the owner on 2026-11-30)" in the rule section; rows and contracts below |
| 3 | Update the VeriFast probe pins so that `tools/verifast/check.py` passes (both proofs) | Not passing. The capacity proof passes; the budget proof was ported to `LedgerCell` and the cfg-only ghost code and passes every check except VeriFast itself, which loses the value of a `LedgerCell` field when it rebuilds a struct value ([verifast.md](verification/verifast.md#port-to-the-ledger-cell-wrapper-2026-11-30-not-passing)) |
| 4 | Keep rule F item 4 | Kept, marked as confirmed by the owner on 2026-11-30 |
| 5 | The concurrent ledger by the same method | Stopped before any product change, at the correspondence of the product's `Relaxed` atomics to vstd's atomics ("Concurrent ledger by the same method" below) |

**Rows moved (decision 2).** Per row, from `premise-stated-not-proved`:

| Contract | Rows | Where | New basis |
| --- | ---: | --- | --- |
| `ledger_reserve` | 3 | `MemoryBudget::reserve` (the `available` store and the two `Reservation` fields) | `direct-source` (reported as `solver-and-source-connected`) |
| `ledger_commit` | 3 | `Reservation::commit` (the `occupied` store and the two `Charge` fields) | `direct-source` |
| `ledger_release` | 2 | `MemoryBudget::release` (the two stores) | `direct-source` |
| `ledger_release` | 5 | the real-build `LedgerCell` bodies (`new`, `get`, `set`, two `Debug` bodies) | stay `premise-stated-not-proved`: the `Cell` form is not verified; the Verus build verifies its `PCell` form, and their correspondence is the trusted fact of the ledger cell wrapper |
| `ledger_cancel` | 4 | the two `Drop` bodies and their two models | `pinned-drop-model` |

Each `direct-source` function carries its own `verus_spec` under
`verus_verify` and is verified by `local-budget` under `--no-cheating`; its
`requires` (the ledger `wf` and, for `release`, a charge token of exactly
`bytes`) remains a premise of its callers, which are the unverified
`Accounting` and `OwnedBudget` forwarders and the `Drop` bodies; their rows are
bound to other contracts and stay stated. The `pinned-drop-model` rows'
model `requires` (a token of the value's bytes) is likewise a premise of
whoever drops the value.

Wrapping-site adapter contracts (bound in the wrapping-memory ledger of
`scripts/verify_wrapping_memory.py`, not certificate rows): `reserved`
(`budget_numeric::pending`), `reserve` (`budget_numeric::reserve`) and
`release` (`budget_numeric::retire`) moved to `verified-caller`: their only
product callers are `MemoryBudget::reserved`, `::reserve` and `::release`.
`commit` and `cancel` (the one wrapping site of `budget_numeric::credit`)
moved to `pinned-drop-model`: the callers are `MemoryBudget::release`,
`Reservation::commit`, the `Reservation` `Drop` body (through its pinned
model) and the model itself. `premise_status.check_verified_callers` pins
this call set (every `budget_numeric::` call in `src/`, by impl and function)
and refuses a new caller, a caller without its `verus_spec`, a changed pinned
`Drop`, a call outside `src/budget.rs`, or a contract whose basis its callers
do not meet. The wrapping-memory ledger now reports 30 established, 1
pinned-drop-model and 22 stated calls (26 established and 27 stated before).

Not moved: `kani:budget::panic_proofs::reservation_and_commit_preserve_every_valid_state`
(a separate Kani proof assuming the invariant on entry, its caller
`OwnedBudget::reserve` passes fabricated tokens), the four credit contracts
(they need the storage owner's retained charge) and
`concurrent_commit_preserves_tokens` (decision 5).

Tests (`scripts/test_verify.py`, `LedgerBasisTests`): the moved rows and the
rows that stay; nothing moves without the `local-budget` target or without a
site; the `budget_numeric` bases and the wrapping-memory premises; refused
defects: a new unverified caller of `retire`, a removed `verus_spec` on
`MemoryBudget::reserve`, a changed `Reservation` `Drop` body, a call outside
`src/budget.rs`, a verified-caller contract whose callee gains a pinned
caller, a verified-caller contract on `credit`, a row basis on a contract that
is not stated by default, and a `pinned-drop-model` row on `Charge::retain`.

**Certificate counts.** From the certificate's own `obligations` and
`obligation_counts` (local `target/verification/i16/unit2/dec/counts2.py`)
over a fresh `owner-protocol` stage (`verify_owner_protocol.py --mutations`,
exit 0, 25 min 6 s, which also reruns `verify_wrapping_memory.py`), a fresh
run of all 33 direct Verus targets, and the other area summaries on disk from
the `433ac6c` runs (their sources are unchanged; they were not rerun). The
earlier column is the `433ac6c` premise table over the same rows:

| Disposition | `433ac6c` | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 109 | 117 |
| instantiated-kani | 38 | 38 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 1 | 1 |
| pinned-drop-model | (none) | 4 |
| premise-stated-not-proved | 987 | 975 |
| unproved | 0 | 0 |
| total | 1,188 | 1,188 |

The full campaign was not run; its known failure (the mutation controls of
`hash-set`, `binary-heap` and `deque`, where `cargo` fails while asking
`rustc` for target information inside a mutation copy; it reproduces on
`235afee`) is unchanged and those three mutation runs are not passes. The
certificate stays incomplete.

**Checks** (2026-11-30; no `src/` file changed in decisions 1 to 4, so the
machine-code identity check does not apply):

| Check | Result |
| --- | --- |
| `python3 scripts/test_verify.py` | 85 tests, OK, 3 min 17 s |
| `bash scripts/verify.sh` (quick) | PASS, 4 min 5 s |
| `cargo test --locked --offline` (default) | 450 passed, 0 failed |
| `scripts/verify_direct_verus.py`, all 33 targets, each with `--no-cheating` | PASS, `local-budget` 330 verified, 6 min 15 s |
| `scripts/verify_owner_protocol.py --mutations` | exit 0, 25 min 6 s; the wrapping-memory ledger 30 established, 1 pinned-drop-model, 22 stated |
| `python3 tools/verifast/check.py` (both proofs) | exit 1: setup and the 9 capacity checks pass; budget: 9 checks pass (assemble, identity, strip, inventory, trusted lemmas, MIR, auto-trait, refinement, controls), VeriFast fails; 31 s |

### Concurrent ledger by the same method: stopped at the ordering correspondence

Decision 5 of 2026-11-30. `src/budget/concurrent.rs` has one ledger word,
`used: AtomicUsize` (`loom::sync::atomic::AtomicUsize` under `jzap_loom`),
read by `load(Relaxed)` in `used()`, `available()` and the first read of
`reserve`, written by `compare_exchange(used, next, Relaxed, Relaxed)` in the
`reserve` loop and by `fetch_sub(bytes, Relaxed)` in `release` (called by
the two `Drop` bodies and by `Accounting::release`). The target property is
the analogue of the local `wf`: `used == sum(pending) + sum(charged)` over
the live tokens and `used <= limit`.

**Where it stops.** Verus can state that property only through vstd's atomic
model: `vstd::atomic::PAtomicUsize` (or `vstd::atomic_ghost`), whose value
is held by a tracked `PermissionUsize` inside an `AtomicInvariant`, and whose
`load`, `compare_exchange` and `fetch_sub` take no ordering argument (probe
`target/verification/i16/unit2/conc/probe/a1.rs`: `compare_exchange(Tracked(p),
cur, new)` and `fetch_sub(Tracked(p), b)` verify, 3 verified, 0 errors). vstd
models every atomic operation as one indivisible step of a single global
interleaving, which is the behaviour of `SeqCst`. The product's operations
are `Relaxed`. A cfg-only wrapper over vstd's type (as for `LedgerCell`)
would therefore rest on a new trusted fact, which this agent did not assume.
Precisely, the fact the proof would need is:

> For the one location `ConcurrentMemoryBudget::used`, every execution of
> the product's `Relaxed` operations has a total order of all operations on
> that location that is consistent with each thread's program order, in
> which each `compare_exchange` and `fetch_sub` reads the value written by
> its predecessor in that order and writes atomically, and each `load`
> returns the value of the latest write before it in that order. This is the
> single-location coherence of the Rust/C++20 memory model
> ([intro.races] coherence, [atomics.order] read-modify-write atomicity),
> which holds for every `memory_order`. With it, a proof in vstd's
> interleaving model whose invariant mentions only `used` and ghost state
> describes every execution of the product, provided that (a) no other
> memory is published or read through `used` (no ordering-dependent data),
> and (b) the order is per location: it need not agree with real time or
> with the order of operations on any other location, so a specification
> may relate the value a `load` returns only to ghost state that changes at
> operations on `used` (a statement that `used()` returns the value "now",
> in real time or relative to another location, would not follow).

Further facts the proof would need, also not assumed: that
`loom::sync::atomic::AtomicUsize` under `jzap_loom` is outside the claim (it
is a test cfg), and the correspondence of the real-build wrapper to vstd's
`PAtomicUsize` operations (the analogue of the `LedgerCell` trusted fact).

**Decision for the owner.** Approve the fact above (as written, or
narrowed), or keep the concurrent ledger stated. If approved, the plan is
the `LedgerCell` method: a crate-private `repr(transparent)` wrapper of the
atomic word with `#[inline]` `new`, `load`, `compare_exchange` and
`fetch_sub` forwarding to it with the same orderings (byte-identity checked
as for `LedgerCell`, plus the `jzap_loom` build), a cfg-only Verus form over
`vstd::atomic_ghost` holding the token authorities in its invariant, ghost
parameters on `reserve`, `release`, `commit` and the getters, pinned models of
the two `Drop` bodies, and the controls of the local ledger. `Accounting<'_>`
would then also need `Accounting::release`, `reserve`, `commit` and `retain`
verified, and `storage::deallocate` needs specifications of `Layout`,
`NonNull` and `alloc::alloc::dealloc` (step 5 of "Ledger proof with real
ghost parameters").

| Step | Result |
| --- | --- |
| Survey of `concurrent.rs` (operations, orderings, callers) | Done, above |
| vstd atomic API probe | Done: no ordering parameter; interleaving (SeqCst) model |
| Wrapper, ghost parameters, proof | Not started: needs the trusted fact above |
| `storage::deallocate` and one owner | Not reached |
| Product files changed | None |
| Loom | The existing `tools/shared-loom` test `concurrent` (with `--cfg jzap_loom --cfg jzap_small_counts`, including `budget_reservation_commit_cancellation`) run as a baseline: 12 passed, 0 failed; nothing in the concurrent ledger changed |

### LedgerCell: real-build form, and VeriFast narrowed (owner approval of 2026-11-30)

The owner approved two steps on 2026-11-30; this section is the first. It
closes the two gaps the ledger proof left beside the Verus target
`local-budget`, as far as the tools allow, and narrows the auxiliary VeriFast
budget proof to what Verus and Kani do not cover.

| Step | Result |
| --- | --- |
| 1. Ledger conservation out of the VeriFast scope | Done. The VeriFast budget proof no longer states or proves the ledger (reserve, commit, cancel, release, the token fractions). That conservation is proved by the Verus direct target `local-budget` under `--no-cheating` ("Ledger proof with real ghost parameters"). This is a transfer of scope: the earlier VeriFast proof did not pass after the ledger cell wrapper, and its failure and probes are kept on record ([verifast.md](verification/verifast.md#port-to-the-ledger-cell-wrapper-2026-11-30-not-passing)) |
| 2. Gap 1: the real-build `LedgerCell` (`Cell` form) | Done with actual-Rust Kani over every `usize`; four of the five rows move to `instantiated-kani` (below) |
| 3. Gap 2: the two pinned `Drop` bodies by VeriFast | Not possible in VeriFast 26.10 without the ledger; both stay `pinned-drop-model`. Minimal reproduction: `tools/verifast/repro/drop-functional-spec.rs` |
| 4. One specification for both forms, pinned | Done: `scripts/ledger_cell_spec.py`, with controls |
| 5. `tools/verifast/check.py` | Passes for both proofs (capacity unchanged; budget narrowed) |

**Gap 1, the real-build form.** `src/budget/ledger_cell.rs` gains a module
`proofs` compiled only under `cfg(all(kani, not(verus_keep_ghost)))` (the
existing pattern of `src/budget/concurrent.rs`). Its four harnesses run the
real-build bodies on the real `core::cell::Cell` with every input a
`kani::any::<usize>()` and no assumption:

| Harness | Clause (the same clause the Verus form assumes) | Verus form |
| --- | --- | --- |
| `ledger_cell_new_holds_every_word` | `new(v)` holds `v` | `new` ensures `final(opening)@.added(old(opening)@, r.id(), value)` |
| `ledger_cell_get_reads_without_writing` | `get` returns the value held and does not change it | `get` requires `g@.word(self.id())`, ensures `r == g@.value_of(self.id())` (the ledger is a shared borrow, so unchanged) |
| `ledger_cell_set_stores_every_word_and_leaves_other_cells` | after `set(v)` the cell holds `v`; another cell keeps its value | `set` ensures `final(g)@.updated(old(g)@, self.id(), value)` (the word map changes at this cell only) |
| `ledger_cell_debug_reads_without_writing` | the real-build `Debug::fmt` reads the word and leaves it | none: the Verus form's `Debug` prints a fixed name and exists only under `verus_keep_ghost` |

"Other cells" is as far as Kani can express it here: two live cells, the
second unchanged by a store to the first. The harnesses run in
`scripts/verify_budget_native.py` (now 8 harnesses), whose `--mutations` run
adds the control `ledger-cell-get-changed` (the real `get` returns
`self.0.get() ^ 1` in a copy; the harness `ledger_cell_new_holds_every_word`
fails as required). The source certificate requires both budget-native
controls.

**The spec pin.** `scripts/ledger_cell_spec.py` holds, per operation, the
Verus form's `requires`/`ensures` text, the SHA-256 of each ghost definition
it uses (`added`, `word`, `value_of`, `updated` in
`src/budget/ledger_ghost.rs`), the exact assertion lines of the Kani harness,
and the postcondition line of the auxiliary VeriFast specification; and the
real-build struct and bodies token for token. It refuses a harness with
`kani::assume` or an input that is not `kani::any()`. A change on either side
fails until the pairing is reviewed. Controls (`scripts/test_verify.py`,
`LedgerBasisTests.test_ledger_cell_spec_pin_refuses_each_defect`), each
refused by the pin and by `check_row_bases`: a changed Verus `ensures` of
`get`; a changed real-build body (`self.0.get() ^ 1`); a weakened Kani
postcondition (the other-cell conjunct removed); a restricted input
(`kani::assume`); a harness input that is a constant; a changed ghost
definition (`updated` without the value conjunct, refused by the pin); a
changed VeriFast postcondition; and the Verus-form `Debug` row listed for the
basis.

**Row basis and certificate.** `premise_status.ROW_BASES['ledger_release']`
lists the real-build `new`, `get`, `set` and the real-build `Debug` body (a
key with the body text, since both `Debug` bodies are `LedgerCell::fmt`) as
`instantiated-kani`. A row gets the basis only while the local-budget target
and all four harnesses (`ROW_KANI`) are in the verified set;
`check_row_bases` runs the spec pin. The certificate reports these rows under
`instantiated-kani`, separate from every solver proof for all `T`, and lists
the instantiation (`LedgerCell real-build form (Cell<usize>), every usize
value`) in `row_bases.instantiated_kani_rows`. The trusted fact of the ledger
cell wrapper (item 3 of its approval) is no longer needed for these four
bodies; what remains trusted is Kani's own boundary (its model of `core` and
CBMC).

| Contract | Rows | Where | Old basis | New basis |
| --- | ---: | --- | --- | --- |
| `ledger_release` | 4 | real-build `LedgerCell::new`, `get`, `set`, `Debug::fmt` | `premise-stated-not-proved` | `instantiated-kani` |

(Reported since the owner decision of 2026-11-30 under the separate basis
`instantiated-kani@method`; see "Per-method Kani basis for the `LedgerCell`
rows" below.)
| `ledger_release` | 1 | Verus-form `Debug::fmt` (verification build only) | `premise-stated-not-proved` | unchanged |

**Gap 2, the `Drop` bodies.** VeriFast checks the specification of a
`Drop::drop` impl against the prototype of `Drop::drop` ("Function prototype
implementation check"): its precondition is the type's `own` predicate. A
functional specification of the `Reservation` `Drop` body (the pinned model's
value clause: `available` grows by exactly the reservation's bytes) needs a
points-to of the `available` word and the fact that the addition does not
wrap, and neither is in the `own` predicate unless the ledger itself is; the
minimal crate `tools/verifast/repro/drop-functional-spec.rs` (an `own`
predicate without the ledger) is refused with `No matching heap chunks:
Reservation_budget<'a>(self, _)` in the prototype check. Putting the ledger
into the `own` and `share` predicates is the earlier VeriFast proof, which
fails at the struct rebuild of `MemoryBudget` (the limitation of the port);
that route was not tried again. The `Charge` body calls `release`, so it has
the same need. Both `Drop` bodies keep `pinned-drop-model`; the VeriFast
manifest classifies them `skipped-specless` with this reason.

**VeriFast, what remains.** The budget subset crate is unchanged in its
assembly (pins, cut ranges, the impl-header desugar with its MIR check, the
auto-trait probe), with these changes: `src/budget.rs` on the verified side is
the desugared product with 8 edits that only put the calls of the then-unsafe
`LedgerCell::get`/`set` into `unsafe` blocks, and no annotation; every
function of `src/budget.rs` is `skipped-specless`; the harness
`retained_charge_round_trip` is removed from the subset root. VeriFast
verifies `budget_numeric::{pending, reserve, credit, retire}`,
`bounded::{wrapping_add, wrapping_sub, wrapping_mul}` and
`LedgerCell::{new, get, set}` for every word. The `MemoryBudget::new` value
postcondition (`occupied` 0, `available` the limit) is no longer claimed by
VeriFast; it is claimed by the Verus target (`new` ensures `r.fresh(..)`,
which fixes both values), and no claim of it was dropped there. The overlay
items added for the conservation proof (the weakened `mem::forget`,
`upcast_usize`, `shared_ref_param_initialized`) stay in the shared overlay
patch but are no longer used by the budget proof; the `Cell` specifications
are still used by `LedgerCell`.

**Machine code.** Product file touched: `src/budget/ledger_cell.rs` (the
`cfg(all(kani, not(verus_keep_ghost)))` module and one comment). The check of
rule F (2), with `RUSTFLAGS="-C symbol-mangling-version=v0"`, `cargo build
--release --locked --offline` of the five executables in
`tools/throughput-analysis` after `cargo clean -p` of both packages: `git
archive 72c1872` and then this tree, built in the same directory
(`/home/user/cgC/w`); `cmp`: all five byte-identical (`deque`,
`jzap-throughput-analysis`, `string`, `binary_heap`, `scratch_slice`);
`tools/perf-audit/codegen_diff.py`: 691, 834, 706, 645 and 573 bodies, 0
differing.

**Certificate counts.** From the certificate's own `obligations` and
`obligation_counts` (local `target/verification/i16/unit2/t1/counts.py`):
fresh `budget-native` (8 harnesses, 2 controls) and `shared` summaries; the
other summaries reused from the runs of the owner decisions of 2026-11-30
(`owner-protocol` and all 33 direct targets of that run; their inputs other
than `src/budget/ledger_cell.rs` are unchanged, and the `local-budget` target
was rerun on this tree: PASS, 330). The full certificate campaign was not run.

| Disposition | Before | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 117 | 117 |
| instantiated-kani | 38 | 42 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 1 | 1 |
| pinned-drop-model | 4 | 4 |
| premise-stated-not-proved | 975 | 971 |
| unproved | 0 | 0 |
| total | 1,188 | 1,188 |

**Checks** (2026-11-30):

| Check | Result |
| --- | --- |
| `python3 scripts/verify_budget_native.py --mutations` | PASS, 8 harnesses, controls `unmodeled-reserve-panic` and `ledger-cell-get-changed` detected, 2 min 36 s |
| `python3 tools/verifast/check.py --offline` (both proofs) | PASS, 20 checks, 32 s |
| `python3 scripts/test_verify.py` | 86 tests, OK, 3 min 11 s |
| `bash scripts/verify.sh` (quick) | PASS, 4 min 9 s |
| `cargo test --locked --offline` (default) | 450 passed, 0 failed |
| `scripts/verify_direct_verus.py --target local-budget` | PASS, 330 verified, 15 s |
| `python3 scripts/verify_shared.py` | PASS, 177 shared source bindings, 63 s |

### Concurrent ledger by a relaxed projection (owner approval of 2026-11-30)

The second step approved on 2026-11-30. The trusted fact is the one stated
under "Relaxed projection" in the rule section; nothing else of vstd's atomic
model is relied on. Verus 0.2026.11.02.8bf68ee, Z3 4.16.0, Rust 1.95.0.

| Step | Result |
| --- | --- |
| 1. Wrapper `LedgerAtomic`, pinned, basis `relaxed-projection` | Done (`src/budget/concurrent/ledger_atomic.rs`, `scripts/ledger_atomic_spec.py`) |
| 2. Byte identity | The five executables byte-identical to `72c1872` on the first form; no iteration was needed |
| 3. Ghost parameters (rule F) and the concurrent `wf` under `--no-cheating` | Done: new direct target `concurrent-budget`; the two `Drop` bodies through pinned models |
| 4. Loom and the reruns | Below |
| 5. `Accounting<'_>` release path | `Accounting::release` verified directly. `storage::deallocate`: stopped, it needs new trusted facts (below) |

**The wrapper.** `ConcurrentMemoryBudget::used` is a `LedgerAtomic`, a
child module of `concurrent` with `#[repr(transparent)]` over `AtomicUsize`,
`#[inline]` `new` (a `const fn`; a non-`const` one under `jzap_loom`), `load`,
`compare_exchange` and `fetch_sub`, each forwarding to the same operation
with `Ordering::Relaxed`, and an `#[inline]` `Debug` that prints the inner
atomic. The call sites in `concurrent.rs` lose their `Ordering` argument
(`self.used.load()`, `self.used.compare_exchange(used, next)`,
`self.used.fetch_sub(bytes)`); the orderings now exist only inside the
wrapper, where the pin fixes them. Under `verus_keep_ghost` the wrapper is a
vstd `PAtomicUsize` and a tracked `AtomicInvariant` whose state holds the
word's permission, a `GhostMapAuth` of the live tokens (one per live
reservation or charge, `Token` of `ledger_ghost.rs`) and a key counter. Its
predicate is the concurrent ledger: the word's value is the sum of the live
tokens and at most the limit. `new` takes the limit as a cfg-only argument;
`load` has no postcondition; `compare_exchange(current, new)` requires
`current <= new <= limit` and on `Ok` returns a token of `new - current`;
`fetch_sub(value)` requires a token of `value` and consumes it.

**What is proved, under `--no-cheating`, on the product source.** The
invariant holds at every atomic step: Verus checks it on opening and closing
around each operation, so `used == sum(live tokens)` and `used <= limit`
hold throughout every interleaving of the vstd model, which by the trusted
fact describes the `Relaxed` executions of the one location. The concurrent
ledger counts reservations and charges in one word, so the analogue of the
local `wf` (`used == sum(pending) + sum(charged)`) is stated over one token
map: a reservation and the charge it becomes hold the same token
(`ConcurrentReservation::commit` passes it on unchanged), and the split into
pending and charged is the Rust type that holds the token.
`ConcurrentMemoryBudget::new` establishes `wf`; `reserve` (`admit`, then the
compare-exchange loop; the loop has the cfg-only invariant `wf` and no token
yet) returns on `Ok` a reservation of exactly `bytes` with a token of
`bytes`; `release` requires a token of `bytes`, so it cannot underflow;
`used` and `available` require `wf` and claim nothing about the value; the
two `Drop` models consume the holder's token through `release`. The loop of
`reserve` is lock-free, not wait-free: its termination is not proved
(`verifier::exec_allows_no_decreases_clause` on `reserve`, under the cfg).
`tools/direct-verus/concurrent-budget.rs` is a verified client (reserve,
commit, drop the charge through its model, reserve and cancel through the
other model). Target `concurrent-budget`: PASS, 333 verified. The
`local-budget` target, which also verifies the whole crate, passes with 347.

**The `Drop` bodies.** `scripts/pinned_drop.py` now also pins
`ConcurrentReservation` and `ConcurrentCharge` of `src/budget/concurrent.rs`
(the `fn drop` item and the model impl by SHA-256; the bodies token for
token once the cfg-only arguments are removed:
`self.budget.release(self.bytes);`; the `Drop` passes only
`Tracked::assume_new()`). The rows get `pinned-drop-model` only while the
target `concurrent-budget` is verified.

**Unverified callers** pass `Tracked::assume_new()` under the cfg: the
concurrent arms of `Accounting::reserve` and the `OwnedConcurrentBudget`
forwarder; the `Drop` bodies. Verus refuses `assume_new` in verified code.

**Machine code.** Product files touched: `src/budget/concurrent.rs`, the new
`src/budget/concurrent/ledger_atomic.rs`, `src/budget.rs`,
`src/budget/owned.rs`, and for step 5 `src/storage.rs`, `src/boxed/call.rs`,
`src/shared.rs`, `src/vec/ownership.rs`, `src/collections/btree_map/bulk.rs`
(cfg-only arguments only). The check of rule F (2) as in the first step
(`git archive 72c1872` and this tree in the same directory, `cargo clean -p`
before each build): `cmp` byte-identical for all five executables, and
`codegen_diff.py` 691, 834, 706, 645 and 573 bodies with 0 differing. Three
of the five (`deque`, `binary_heap`, `scratch_slice`) instantiate the
concurrent budget, so the inlined wrapper is in their code. Run twice: after
the wrapper and the ghost parameters, and again after step 5. Outside the
executables, a program printing `{:?}` and `{:#?}` of a `ConcurrentMemoryBudget`
through reserve, commit and drop, its size (16) and alignment (8) and its
auto traits (`Send`, `Sync`, `Unpin`, `UnwindSafe`, `RefUnwindSafe`) prints
the same against `72c1872` and this tree.

**Controls.** Solver controls on the `concurrent-budget` target, each edit
restored after its run (local `target/verification/i16/unit2/t2/controls/`):

| Control | Result |
| --- | --- |
| `release` without the token precondition | refused: precondition not satisfied (the wrapper's `fetch_sub`) |
| `compare_exchange` mints a token of one byte more | refused: postcondition not satisfied |
| `fetch_sub` keeps the token in the authority | refused: invariant does not hold at the end of the block |
| `reserve` claims a token of one byte more | refused: postcondition not satisfied |
| `load` claims `r == 0` | refused: postcondition not satisfied |
| `compare_exchange` without `new <= limit` | refused: invariant does not hold at the end of the block |
| `Accounting::release` releases `bytes - 1` on the concurrent arm | refused: precondition not satisfied |
| `assume(false)` in the wrapper | refused by `--no-cheating` |
| `Tracked::assume_new()` in the verified `release` | refused (VIR: `assume_new` not supported) |
| a concurrent `Drop` model passing `Tracked::assume_new()` | refused by the pin (`pinned Drop model changed`) before Verus |

Pin controls (`scripts/test_verify.py`,
`LedgerBasisTests.test_relaxed_projection_pin_refuses_each_defect`), each
refused by `ledger_atomic_spec.check` and by `check_row_bases`: a `load`
postcondition bounded by the ledger (`r <= limit`) and one relating `load` to
a live token (Verus proves both from the invariant, so only the pin refuses
them); `SeqCst` in the real-build `load`; `Acquire` as the failure ordering of
`compare_exchange`; `fetch_add` in place of `fetch_sub`; an added `swap`
operation; the invariant without `used <= limit`; a `fence` in the concurrent
ledger; a second access to the word (`self.used.load()` in `available`).
`PinnedDropTests.test_concurrent_drop_bodies_are_pinned` refuses a changed
concurrent `Drop` body, a changed model and a model passing `assume_new`.
`LedgerBasisTests.test_concurrent_rows_move_only_with_the_concurrent_target`
checks the rows below and that the `local-budget` target does not stand in
for `concurrent-budget`.

**Rows moved.** Per row, from `premise-stated-not-proved`:

| Contract | Rows | Where | New basis |
| --- | ---: | --- | --- |
| `concurrent_commit_preserves_tokens` | 4 | `ConcurrentMemoryBudget::new` (the core form), `used`, `available`, `ConcurrentReservation::commit` | `direct-source` |
| `shared_release_credit` | 1 | `ConcurrentMemoryBudget::release` | `direct-source` |
| `shared_release_credit` | 1 | `Accounting::release` (step 5) | `direct-source` |
| `concurrent_commit_preserves_tokens` | 2 + 2 new | the two concurrent `Drop` bodies, and their two models (new rows) | `pinned-drop-model` |
| `concurrent_commit_preserves_tokens` | 6, new rows | the real-build wrapper: `new` (core and loom), `load`, `compare_exchange`, `fetch_sub`, the real-build `Debug` (its `Debug` of `AtomicUsize` is the same `Relaxed` load) | `relaxed-projection` |
| `concurrent_commit_preserves_tokens` | 1, new row | the Verus-form `Debug` of the wrapper (verification build only) | stays stated |

Stay stated: the `jzap_loom` form of `ConcurrentMemoryBudget::new` (a test
build; not verified), `limit`, the two `bytes` getters, `retain` and
`ConcurrentBudget::try_clone` (no specification of their own; the owner's
decision 2 on these no-arithmetic rows is still open), and every `Accounting`,
`AccountingReservation`, `AccountingCharge` and `OwnedConcurrentBudget`
forwarder except `Accounting::release`.

**Step 5: `Accounting<'_>` and `storage::deallocate`.** With the concurrent
ledger verified, `Accounting<'_>` is accepted by Verus (`verus_verify` on the
enum). `Accounting::release` gets two cfg-only ghost parameters (the local
ledger's ghost and the charge token) and the requirement
`self.charged_by(g, token, bytes)`: for `Local(b)`, `b.wf(g)` and a charge
token of `bytes` in that ledger; for `Concurrent(b)`, `b.wf()` and a token of
`bytes`; nothing for `Unmetered`. It verifies, and its row is `direct-source`.
Its seven bare-count callers (`storage::deallocate`, `storage::reallocate`,
`CallRelease::drop`, `WeakRelease::drop`, `Vec::into_std`,
`BTreeMap::try_append` twice) pass `Tracked::assume_new()` and are not
verified, so the requirement is a premise of theirs and their rows stay
stated. Verifying `storage::deallocate` was tried on a copy of the tree
(`verus_verify` on the function) and stopped before any proof: Verus refuses
the types `core::ptr::NonNull` and `core::alloc::Layout` and the functions
`Layout::size`, `NonNull::as_ptr` and `alloc::alloc::dealloc` (no vstd
specification). Each would need an `external_type_specification` or an
`assume_specification` in `tools/direct-verus/std-specs.rs`, a new trusted
fact, which was not added. **Stop for the owner:** to continue, approve
specifications of `NonNull<u8>` (as an opaque pointer type), `Layout` (with
`size`), `NonNull::as_ptr` and `alloc::alloc::dealloc` (no postcondition,
precondition the caller's ownership of the allocation), or keep the storage
boundary stated. (Approved on 2026-11-30 and done: "`storage::deallocate` over
trusted std entries" below.)

**Certificate counts.** From the certificate's own `obligations` and
`obligation_counts` (local `target/verification/i16/unit2/t1/counts.py`, with
the fresh direct summary): fresh `owner-protocol` (with mutations), all 34
direct targets, `shared` and `budget-native` summaries of this tree; the
`string`, `btree`, `btree-set`, `hash-map`, `hash-set`, `binary-heap`,
`deque` and `scratch-slice` summaries reused from earlier runs (their binding
lists do not contain the rows that moved; `src/collections/btree_map/bulk.rs`,
`src/shared.rs`, `src/vec/ownership.rs`, `src/boxed/call.rs` and
`src/storage.rs` changed by cfg-only arguments, and those stages were not
rerun). The full certificate campaign is reported under the checks below.

| Disposition | After the first step | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 117 | 123 |
| instantiated-kani | 42 | 42 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 1 | 1 |
| pinned-drop-model | 4 | 8 |
| relaxed-projection | (none) | 6 |
| premise-stated-not-proved | 971 | 964 |
| unproved | 0 | 0 |
| total | 1,188 | 1,197 |

The 9 new rows are the two concurrent `drop_model` bodies and the seven
wrapper bodies (two `new`, `load`, `compare_exchange`, `fetch_sub`, two
`Debug`).

**Checks** (2026-11-30):

| Check | Result |
| --- | --- |
| `scripts/verify_direct_verus.py`, all 34 targets, each with `--no-cheating` | PASS, 6 min 15 s; `concurrent-budget` 333, `local-budget` 347 |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0, 23 min 45 s |
| `python3 scripts/verify_wrapping_memory.py --mutations` | exit 0, 11 min 40 s (another session's Kani runs shared the machine); 53 calls: 30 established, 1 pinned-drop-model, 22 stated (unchanged) |
| `python3 scripts/test_verify.py` | 89 tests, OK, 3 min 7 s |
| `bash scripts/verify.sh` (quick) | PASS, 3 min 26 s |
| `cargo test --locked --offline` (default; `--all-features`) | 450 passed, 0 failed; 462 passed, 0 failed |
| `python3 scripts/verify_budget_native.py --mutations` | PASS, 8 harnesses, 2 controls, 2 min 35 s |
| `python3 scripts/verify_shared.py` | PASS, 186 shared source bindings, 60 s |
| `python3 tools/verifast/check.py --offline` (both proofs) | PASS, 30 s |
| `tools/shared-loom`, `--test concurrent` with `--cfg jzap_loom --cfg jzap_small_counts` | 12 passed, 0 failed |
| byte identity (five executables, twice) | byte-identical, 0 differing bodies |

The first round of these checks found three scripts that read the old text
of the bare-count release calls (`scripts/verify_panic_state.py` and
`scripts/credit_bindings.py` order checks, and the `duplicate_release`
mutation of `verify_owner_protocol.py`) and one count table in
`scripts/test_verify.py`; they were updated to the new call text (same
checks, same order) and the affected checks were run again (the results
above). Pins renewed for the cfg-only call arguments of step 5: the body pins
of `scripts/shared_bindings.py` and `scripts/caller_bindings.py`, the
reviewed whole-file pin of `src/collections/btree_map/bulk.rs` in
`scripts/btree_bindings.py`, and the VeriFast budget manifest.

**Certificate campaign on `5b1e87a`: not passed.** `scripts/verify_panic_paths.py`
completed `link-fixture-build`, `source-routing-build` and `budget-native`
(exit 0). The session's 2-hour background limit then stopped it inside
`direct-foundation`, which takes about 2 h 30 min. Nothing was assembled, and
the counts above come from the certificate's obligation table, not from an
assembled certificate.

**Independent rerun on `5b1e87a` (2026-11-30).** The five benchmark
executables, built in the same directory against `72c1872`, are
byte-identical (`cmp`). `codegen_diff.py` reports 0 differing function
bodies (691/834/706/645/573). `scripts/verify_direct_verus.py` passes all 34
targets. The `concurrent-budget` (333) and `local-budget` (347) targets pass
with `--mutations`, and their 4 actual-source controls are detected.
`tools/verifast/check.py`, `scripts/ledger_atomic_spec.py` and
`scripts/ledger_cell_spec.py` pass.

**Mutation-copy cargo failure, investigated (2026-11-30).** All recorded
failures (2026-11-29 22:37 to 2026-11-30 00:08) predate a container restart.
After the restart, the certificate's own stage commands were run on a clean
`git archive` of `bda28dd`:

| Stage | Command | Result | Time |
|---|---|---|---|
| hash-set | `python3 scripts/verify_hash_set.py --kani --mutations` | pass, complete | 11 min 58 s |
| binary-heap | certificate stage command | pass, complete | 1,103 s |
| deque | certificate stage command | pass, complete | 663 s |

The failure did not reproduce with standard input closed, set to
`/dev/null`, or set to a text file. No cargo configuration or stray manifest
exists. The stray text in the failed logs matches the warnings of `rustix`'s
build-script probe (`can_compile`, whose output goes to a null device).
Presumed cause: the pre-restart container's environment. The mechanism is
unconfirmed because that container no longer exists. These three stage
passes do not stand for an assembled certificate. The full campaign has not
been rerun since.

### `storage::deallocate` over trusted std entries (owner approval of 2026-11-30)

The owner approved on 2026-11-30 new trusted facts for the storage boundary,
restating the pinned Rust 1.95 documentation, by the precedent of
`core::mem::forget`. Verus 0.2026.11.02.8bf68ee, Z3 4.16.0, Rust 1.95.0.

| Step | Result |
| --- | --- |
| 1. Trusted std entries | Five entries added to `tools/direct-verus/std-specs.rs` (below); `scripts/verus_std_specs.py` binds core and alloc sources and pins each entry's whole text |
| 2. `storage::deallocate` verified directly | Done: no `assume_new` inside it; its charge token is a cfg-only ghost parameter. Its two rows move to `direct-source` |
| 3. Recorded | In the trusted-items list of "Ledger proof with real ghost parameters" and in each entry comment, "approved by the owner on 2026-11-30" |
| 4. Pins | Renewed (list below); no check weakened |

**The entries** (verbatim, from `tools/direct-verus/std-specs.rs`):

```rust
#[verifier::external_type_specification]
#[verifier::external_body]
pub struct ExLayout(core::alloc::Layout);

#[verifier::external_type_specification]
#[verifier::external_body]
#[verifier::reject_recursive_types(T)]
pub struct ExNonNull<T: core::marker::PointeeSized>(core::ptr::NonNull<T>);

pub uninterp spec fn layout_size(layout: core::alloc::Layout) -> usize;

pub assume_specification[ core::alloc::Layout::size ](layout: &core::alloc::Layout) -> (r: usize)
    ensures
        r == layout_size(*layout),
;

pub assume_specification<T: core::marker::PointeeSized>[ core::ptr::NonNull::<T>::as_ptr ](p: core::ptr::NonNull<T>) -> *mut T;

pub assume_specification[ alloc::alloc::dealloc ](ptr: *mut u8, layout: core::alloc::Layout);
```

Each is bound to its declaration and documentation line in the installed
Rust 1.95 source: `pub struct Layout {` ("Layout of a block of memory."),
`pub struct NonNull<T: PointeeSized> {` ("`*mut T` but non-zero and
[covariant]."), `pub const fn size(&self) -> usize` ("The minimum size in
bytes for a memory block of this layout."), `pub const fn as_ptr(self) -> *mut
T` ("Acquires the underlying `*mut` pointer.") and, in `alloc/src/alloc.rs`,
`pub unsafe fn dealloc(ptr: *mut u8, layout: Layout)` ("Deallocates memory
with the global allocator.", "See [`GlobalAlloc::dealloc`]."). What each
states: the two types are opaque (no field, view or invariant; the
`PointeeSized` bound of `NonNull` is the declared bound, which an external
type specification must repeat, so the crate enables
`#![feature(sized_hierarchy)]`); `Layout::size` returns `layout_size` of the
layout, an uninterpreted function, so two calls on one layout agree and
nothing else is known about the value; `as_ptr` and `dealloc` have no
postcondition, and `dealloc` has no precondition: Verus does not model the
allocation, so the documented safety contract of `dealloc` (the block was
allocated by this allocator with this layout) is not checked by Verus and
stays the Rust `unsafe` contract of `deallocate`'s caller.

**The checker.** `scripts/verus_std_specs.py` now reads the `core` and `alloc`
sources of the sysroot, pins the whole text of every entry (whitespace
removed) instead of a substring, pins the set of entries, types and spec
functions, refuses `admit`, `assume(`, `axiom`, `broadcast`,
`external_fn_specification` and `proof fn`, and refuses any text outside the
pinned entries and the crate frame (`#![feature(sized_hierarchy)]`,
`extern crate alloc;`, `use vstd::prelude::*;`, `verus! { }`). The pinning of
the whole text is a strengthening: the previous check accepted an entry with
an added `ensures` clause. Controls (`python3 scripts/verus_std_specs.py
--controls`, each refused): a strengthened `Layout::size` (`r > 0` added); a
changed `Layout::size` postcondition; a postcondition on `as_ptr`; a
precondition on `dealloc`; a strengthened `select_unpredictable`
(`r == true_val` added); a postcondition on `forget`; an extra entry
(`alloc::alloc::alloc`); an extra uninterpreted spec function; an extra
`broadcast axiom`; an extra spec function with a body beside `Layout`; a
removed entry; a changed documentation line of `dealloc` and a changed
declaration of `Layout::size` in a copy of the library sources.

**`deallocate`.** Under `cfg(verus_keep_ghost)` it is `verus_verify` with

```rust
requires budget.charged_by(old(g)@, token@, jzap_verus_std_specs::layout_size(layout)),
```

and two cfg-only parameters `g: &mut Tracked<LedgerGhost>` and
`token: Tracked<Token>` that it passes to `Accounting::release`. Nothing else
changed in it (the parameter list is reflowed by rustfmt). Its nine call
sites (`storage::reallocate`, the `Drop` bodies of `boxed::AllocationGuard`,
the `Vec` and `VecDeque` allocation guards, `shared::Allocation` and
`hash_map::raw`'s guard, `Strong::try_from_box_with`, `btree_map::node::free`
and `IntoIter::take`) pass `Tracked::assume_new()` under the cfg and are not
verified; the requirement is a premise of theirs and their rows stay stated.
The target `local-budget` verifies it (348 obligations, was 347; the
`concurrent-budget` target, which verifies the whole crate too, 334, was 333).
Solver controls on copies (local `target/verification/i16/unit2/t3/controls/`):

| Control | Result |
| --- | --- |
| `deallocate` without its `requires` | refused: precondition not satisfied (347 verified, 1 error) |
| `Layout::size` entry without its postcondition (the pin bypassed for this run only) | refused: precondition not satisfied (347, 1) |
| `Tracked::assume_new()` inside `deallocate` | refused (VIR: `assume_new` not supported) |
| `release(layout.align(), ..)` | refused (VIR: `Layout::align` not supported; no entry for it) |
| `dealloc-charge-bytes` (mutation in `verify_direct_verus.py --mutations`): the token of `0` bytes | refused, detected |

**Rows moved.** `ROW_BASES['released_credit']` lists `('src/storage.rs', '',
'deallocate')` (a free function; `_verified_function` now also accepts a
free function, whose attributes start after the previous item's closing
brace):

| Contract | Rows | Where | Old basis | New basis |
| --- | ---: | --- | --- | --- |
| `released_credit` | 2 | `storage::deallocate` (the `dealloc` block and the `release` call) | `premise-stated-not-proved` | `direct-source` (reported as `solver-and-source-connected`) |

The row of the `dealloc` block is bound to `released_credit` (the credit
contract); its memory-safety premise is not claimed by this move.

**Pins renewed** (each for the cfg-only call arguments only; the same checks):
the whole-file review hashes of `src/collections/btree_map/node.rs` and
`iter.rs` (`scripts/btree_bindings.py`), `src/collections/hash_map/raw.rs`
(`scripts/hash_map_bindings.py`) and `src/deque.rs` (`scripts/verify_deque.py`);
the body pins of the `free` and `IntoIter::take` bodies
(`scripts/btree_bindings.py`), the two `VecDeque` allocation-guard bodies
(`scripts/deque_callers.py`), the `shared::Allocation` drop and
`try_from_box_with` bodies (`scripts/shared_bindings.py`), the accounting and
storage-call texts of `deallocate`, `reallocate`, `Box`'s and `Vec`'s guards
(`scripts/caller_bindings.py`) and the `reallocate` call text in
`scripts/credit_bindings.py`; the anchor of the `free-kind` mutation of
`scripts/verify_btree.py`. One check learned a new form: the unsafe-operation
scanner of `scripts/caller_bindings.py` (`parsed_operations`) saw
`vstd::prelude::Tracked::assume_new` as a call inside the unsafe blocks of the
callers and refused it (first failure of `verify_owner_protocol.py`, below).
It now removes that call only when every textual occurrence in the block is a
`#[cfg(verus_keep_ghost)]` argument (erased from every product build), and
fails otherwise; the allowed-call list is unchanged. Control:
`LedgerBasisTests.test_ghost_constructor_in_unsafe_block_only_as_cfg_argument`
(the attribute removed from one occurrence is refused). Unit tests:
`test_deallocate_rows_move_and_its_callers_stay_stated` (the two rows move only
with `direct:local-budget`; `deallocate` without `verus_spec` or without
`verus_verify` is refused).

**Machine code.** Product files touched (cfg-only items, parameters and
arguments, and one comment): `src/storage.rs`, `src/boxed.rs`, `src/vec.rs`,
`src/deque.rs`, `src/shared.rs`, `src/shared/convert.rs`,
`src/collections/hash_map/raw.rs`, `src/collections/btree_map/node.rs`,
`src/collections/btree_map/iter.rs`. Rule F (2) as before (`git archive
72c1872` and this tree in the same directory, `cargo clean -p` before each
build): byte-identical by `cmp` for all five executables (`deque`,
`jzap-throughput-analysis`, `string`, `binary_heap`, `scratch_slice`), and
`codegen_diff.py` 691, 834, 706, 645 and 573 bodies with 0 differing. Run
twice: after the product change, and again on the final tree of both steps.

Certificate counts and the checks of this step are recorded with the next
step, in "Certificate counts and checks after both steps" below; the checks
were run once, on the tree of both steps.

### Per-method Kani basis for the `LedgerCell` rows (owner decision of 2026-11-30)

The four real-build `LedgerCell` rows (`new`, `get`, `set`, the real-build
`Debug::fmt`; contract `ledger_release`) were reported under
`instantiated-kani`, but that basis is defined as an owner invariant with an
inductive closure, accepted only while `scripts/owner_closure.py` reports the
owner closed. These rows are per-method functional Kani proofs over every
`usize` with a specification pinned by `scripts/ledger_cell_spec.py`. The owner
chose to report them under their own basis name, `instantiated-kani@method`,
defined in the rule section ("Per-method instantiated Kani"), never merged
into `instantiated-kani` or any other basis.

**Implementation** (`scripts/premise_status.py`): `METHOD_KANI =
'instantiated-kani@method'`, a disposition and a named basis of its own
(`DISPOSITIONS`, `NAMED_BASES`); the four `ROW_BASES['ledger_release']`
entries use it; `ROW_KANI` names the body-mutation control
`ledger-cell-get-changed` (pinned as `ledger_cell_spec.CONTROL`); `row_basis`
gives the basis only while all four harnesses and
`kani-control:ledger-cell-get-changed` are in the verified set;
`check_row_bases` refuses a row outside `ROW_KANI`, of another type than
`ledger_cell_spec.TYPE`, without a pinned clause, a `ROW_KANI` control other
than the pinned one, and `instantiated-kani` used as a row basis.
`scripts/source_certificate.py` adds `kani-control:<name>` for every
detected `budget-native` control to the verified set (the stage already
requires both controls detected), lists the instantiation under
`row_bases.instantiated_kani_method_rows` (was `instantiated_kani_rows`) and
names the basis in the completion rule.

**Controls** (`scripts/test_verify.py`,
`LedgerBasisTests.test_method_kani_basis_is_separate_and_refused_off_the_spec`
and the updated `test_rows_inside_the_verified_methods_move_and_the_rest_stay_stated`):
the basis on a row of another file (`MemoryBudget::occupied`), on an unpinned
method of the wrapper (`LedgerCell::replace`) and on another type in the
wrapper file is refused by `check_row_bases` (the certificate's check);
`instantiated-kani` as a row basis is refused; a `ROW_KANI` control other
than the pinned body mutation is refused; each of the four harnesses and the
control marker, when missing from the verified set, leaves the row stated;
the Verus-form `Debug` body is still refused.

**Rows moved:**

| Contract | Rows | Where | Old basis | New basis |
| --- | ---: | --- | --- | --- |
| `ledger_release` | 4 | real-build `LedgerCell::new`, `get`, `set`, `Debug::fmt` | `instantiated-kani` | `instantiated-kani@method` |

### Certificate counts and checks after both steps (2026-11-30)

**Counts.** From the certificate's own `obligations` and `obligation_counts`
(local `target/verification/i16/unit2/t3/counts/counts.py`), with fresh
`owner-protocol` (with mutations), all 34 direct targets, `budget-native`
(with mutations) and `shared` summaries of this tree. The `string`,
`btree-set`, `hash-set`, `binary-heap` and `scratch-slice` summaries are
reused from earlier runs. `verify_deque.py`, `verify_hash_map.py` and
`verify_btree.py` were run fresh without `--kani` (their pins changed); their
summaries then list no Kani harnesses for VecDeque and HashMap, so 18 rows
bound to those harnesses count as `unproved` in that raw run. Counted with
those harness names (`verify_deque.HARNESSES`, `verify_hash_map.HARNESSES`,
whose Kani runs were not repeated in this session) taken as verified, as in
the earlier runs, the counts are:

| Disposition | Before | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 123 | 125 |
| instantiated-kani | 42 | 38 |
| instantiated-kani@method | (none) | 4 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 1 | 1 |
| pinned-drop-model | 8 | 8 |
| relaxed-projection | 6 | 6 |
| premise-stated-not-proved | 964 | 962 |
| unproved | 0 | 0 |
| total | 1,197 | 1,197 |

**The full certificate campaign (`scripts/verify_panic_paths.py`) was not run
on this source.** No certificate was assembled; the counts above come from the
obligation table.

**Checks** (2026-11-30, all fresh on the final tree unless stated):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity (`git archive 72c1872` vs this tree, same directory) | five executables byte-identical, 0 differing bodies | 47 s |
| `python3 scripts/verify_direct_verus.py` (all 34 targets, `--no-cheating`) | PASS; `local-budget` 348, `concurrent-budget` 334 | 6 min 43 s |
| `scripts/verify_direct_verus.py --target local-budget --mutations` | PASS; 5 controls detected (the 4 budget controls and `dealloc-charge-bytes`) | 63 s |
| `python3 scripts/verus_std_specs.py --controls` | 13 controls refused | under 1 s |
| `python3 tools/verifast/check.py --offline` (both proofs) | ALL PASSED | 33 s |
| `python3 scripts/ledger_cell_spec.py`, `python3 scripts/ledger_atomic_spec.py` | exit 0 | under 1 s each |
| `python3 scripts/test_verify.py` | 92 tests, OK | 3 min 19 s |
| `bash scripts/verify.sh` (quick) | PASS | 4 min 47 s |
| `cargo test --locked --offline` (default; `--all-features`) | 450 passed, 0 failed; 462 passed, 0 failed | 44 s; 23 s |
| `python3 scripts/verify_budget_native.py --mutations` | PASS, 8 harnesses, 2 controls | 2 min 51 s |
| `python3 scripts/verify_shared.py` | PASS, 186 shared source bindings | 61 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0 (third rerun; first failures below) | 27 min 38 s |
| `python3 scripts/verify_wrapping_memory.py --mutations` | exit 0; 53 calls: 30 established, 1 pinned-drop-model, 22 stated (unchanged) | 13 min 3 s |
| `python3 scripts/verify_deque.py`, `verify_hash_map.py`, `verify_btree.py` (pins changed; without `--kani`) | pass (`complete=False`, as without `--kani`) | 16 s, 25 s, 9 min 42 s |

`verify_wrapping_memory.py`, `verify_deque.py`, `verify_hash_map.py` and
`verify_btree.py` ran before the last change to `scripts/caller_bindings.py`
and `scripts/verify_owner_protocol.py`, which none of them reads. Not run:
the Kani harnesses of the VecDeque, HashMap and B-tree stages (`--kani`),
`scripts/verify_panic_state.py` (part of the 2.5-hour `direct-foundation`
certificate stage; its `deallocate` order assertions read text that did not
change), and the full certificate campaign.

**First failures** (each fixed without weakening and rerun):
`verify_owner_protocol.py --mutations` failed three times before passing:
(1) `caller_bindings.audit_operations` refused `vstd::prelude::Tracked::assume_new`
as an unbound call inside the callers' unsafe blocks (15 min 24 s); (2) after
that was allowed only in `audit_operations`, `callsite_projection.generate`
refused the same call (15 min 40 s), so the cfg-only filter moved into
`parsed_operations`, used by every consumer; (3) the anchor of its
`duplicate_release` mutation still had the old `assume_new` arguments of
`deallocate`'s release call (25 min 59 s); it now duplicates the call with the
new ghost arguments, the same control. `test_verify.py` first failed once on
the count table of `test_certificate_rows_have_no_fixed_disposition`, which
gained the zero entry of the new disposition. `verify.sh` (quick) first failed
on the review hash of `src/deque.rs` in `scripts/verify_deque.py`, before the
pins were renewed.

### Charge ownership: owner decisions of 2026-11-30, second set

Background: the premise of the four credit contracts (`allocation_credit`,
`reallocation_credit`, `released_credit`, `transferred_credit`; 123 stated
rows, 94 of them in Box) is charge ownership. Two blockers were found before
any change: (A) an owner calls `policy.budget()` at allocation and again at
release, so the two calls must name the same ledger, and for `OwnedBudget`
and `OwnedConcurrentBudget` (`src/budget/owned.rs`) the ledger comes through
`Strong::as_ref` (`unsafe { &*data(self.ptr) }`, `src/shared/traits.rs`),
which Verus does not accept; (B) releases happen in `Drop` bodies, which
cannot take the ghost ledger `g`, and a local-ledger invariant field cannot
be built under the Verus cfg alone (local probes,
`target/verification/i16/unit2/localinv-probe/`). The owner decided:

| # | Decision (2026-11-30) | Status |
| --- | --- | --- |
| 1 | The change of the unsafe-operation scanner in `1313c04`/`834b3fa` is approved: `parsed_operations` (`scripts/caller_bindings.py`) drops `vstd::prelude::Tracked::assume_new` from an unsafe block's operations only when every textual occurrence in the block is a `#[cfg(verus_keep_ghost)]` argument, and fails otherwise | Approved; recorded here. No change |
| 2 | Blocker A is solved by a Verus form of `Strong::as_ref` over vstd raw pointers with a tracked read permission (`ptr_ref(self.ptr, Tracked(self.perm.borrow()))`, `requires perm.ptr() == ptr && perm.is_init()`, `ensures *r == perm.value()`, so two calls return the same value), in the dual-form pattern of `LedgerCell`: the real-build body unchanged, a cfg-only ghost permission field on the handle, a cfg-only Verus body, and real-build correspondence evidence. Where the permission is created (Rc/Arc construction) and duplicated (clone) and those paths are not verified, one cfg-only `assume_new` at construction is allowed and that row stays stated (the unit 6 premise "payload live while a strong handle exists"). Goal: a verified determinism postcondition of `OwnedBudget::budget` and the concurrent form, usable by owners. A non-cfg change, a new trusted fact, or touching the shared counter protocol beyond cfg-only fields stops the step | Stopped at the probes, before any committed product change ("Step A: stopped" below) |
| 3 | Blocker B is solved by a new basis, `pinned-ownership-induction`, defined in the rule section ("Pinned ownership induction") before it is used: the ghost arguments at owner release and transfer sites are justified by (a) the scanner-pinned writer set of the ledger words, (b) the scanner-pinned writer set of each owner's charge fields with Rust move semantics and the Verus protocol model `owner-credit.verus.rs`, and (c) the policy determinism of step A. Public `unsafe` entry points and user-site macro rows are not covered. Pilot on Box only, then stop | Rule defined; pilot not started: no row can meet condition (c) while step A is stopped |

### Step A: stopped at the trait bounds of `Strong`

Stopped on 2026-11-30 at the stop condition of decision 2. No product file
changed (`git diff 834b3fa -- src` is empty); no script, binding, pin or
status changed. Verus 0.2026.11.02.8bf68ee, Z3 4.16.0, Rust 1.95.0; each
probe is the `local-budget` command of `scripts/verify_direct_verus.py`
(`src/lib.rs` with `--no-cheating` and the composition) on a copy of
`834b3fa` from `git archive` (local, outside the repository; diffs and logs
in `target/verification/i16/unit2/stepA/`). The copy verifies unchanged:
348 verified, 0 errors.

The decision's probe (`q.rs`, a non-generic `Strong { ptr: *mut Ledger,
perm: Tracked<&PointsTo<Ledger>> }` with `as_ref` by `ptr_ref`) verifies
again under `--no-cheating`: 2 verified, 0 errors. The product handle is
generic, `Strong<T: ?Sized, C: Counter, P: SharedPolicy>` with the field
`ptr: NonNull<Control<C, P, T>>`, and `OwnedBudget` holds
`Rc<MemoryBudget>`, which is `Strong<MemoryBudget, LocalCount, Unmetered>`.
For Verus to accept a ghost field and a Verus body on it, the struct must be
known to Verus, and with it every type and trait it names:

| Probe | Cfg-only change on the copy | Verus result |
| --- | --- | --- |
| P1 | `verus_verify` on `Strong` | refused: `cannot use type shared::Control` (ignored, outside `verus!`) |
| P2 | P1 and `verus_verify` on `Control` | refused: type parameter `C` of `Strong` must be `reject_recursive_types` |
| P3 | P2 and `reject_recursive_types(T, C, P)` | refused: traits `Counter` and `SharedPolicy` unknown |
| P4 | P3 and `verus_verify` on the traits of the bounds: `Counter` and its `Sealed`, `SharedPolicy`, `AllocationPolicy` and its `Sealed`, `TryClone` | refused: the default methods of `TryClone` name `CopyWitness`, `Vec`, `InitSlot` and `Rejected` and call `InitSlot::get` and `InitSlot::write`, none known to Verus (Verus suggests `assume_specification`s of these product functions) |
| P5 | P4 with `verifier::external` on the five default methods of `TryClone` | refused: "an individual item of a trait cannot be marked external" |
| P6 | P4 with `verifier::external` on the whole `TryClone` | Verus panics (`compute_dyn_compatibility: missing trait TryClone`) |

So the Verus form needs one of the following, each outside decision 2:

1. making `TryClone` known to Verus, which verifies its default method
   bodies and therefore needs `Vec`, `InitSlot`, `CopyWitness` and
   `Rejected` known and their called methods verified: a verification of a
   large part of the crate, not a cfg-only field and body on the handle;
2. `assume_specification` entries for product functions
   (`InitSlot::get`, `InitSlot::write` and the like): new trusted facts, and
   refused by `--no-cheating` for functions of the product crate;
3. making the `Counter` trait known to Verus, which is required by the
   bound `C: Counter` of `Control` and `Strong` (P3): an attribute on the
   shared counter protocol beyond a cfg-only field.

The same bounds stop the other half of the goal independently of `Strong`:
`OwnedBudget::budget` is the `AllocationPolicy` trait method, and a verified
implementation of it needs `AllocationPolicy`, and so `TryClone`, known to
Verus (P4).

Not done: the permission field, the Verus body, the correspondence evidence,
any row move, and the checks of the step (no committed file other than this
document changed; the machine-code check does not apply). The pilot of
`pinned-ownership-induction` was not started: every Box owner can hold an
`OwnedBudget` or `OwnedConcurrentBudget` (the `P` of `Box<T, P>` is any
`AllocationPolicy`), so condition (c) fails for every Box row of the four
credit contracts.

**Decisions for the owner.**

1. A different evidence form for condition (c), each a new approval:
   (i) per-method actual-Rust Kani on the real `OwnedBudget::budget` and
   `OwnedConcurrentBudget::budget` (two calls on one value return
   `Accounting::Local`/`Concurrent` of the same pointer, by `ptr::eq`), in
   the manner of `instantiated-kani@method`, whose rule now admits only the
   `LedgerCell` rows; or (ii) a pinned structural fact: `budget` of both
   types is the pinned text `Accounting::Local(self.ledger())` /
   `Accounting::Concurrent(self.ledger())`, `ledger` is `self.inner.as_ref()`,
   `inner` has no writer after construction, and `Strong::as_ref` is the
   pinned `unsafe { &*data(self.ptr) }` with `ptr` never written (a
   scanner fact, with the unit 6 premise "payload live while a strong handle
   exists" stated).
2. Restrict the pilot to the policy types whose `budget` is a pure match on
   a `Copy` value (`Budget<'_>`, `Unmetered`, `ConcurrentBudget<'_>`, and
   `&P` of those). Box is generic in `P`, so a Box row would then have the
   basis only for those instantiations, listed with the row; this is a
   change of what a row's basis states and needs approval.
3. Approve making `TryClone`, `AllocationPolicy`, `SharedPolicy` and
   `Counter` known to Verus (option 1 above), as a separate unit of work.

### Charge ownership: owner decisions of 2026-11-30, third set

After the stop of step A the owner decided on 2026-11-30:

| # | Decision (2026-11-30) | Status |
| --- | --- | --- |
| 1 | Condition (c), policy determinism, is proved by actual-Rust Kani on the real `OwnedBudget::budget` and `OwnedConcurrentBudget::budget` (`src/budget/owned.rs`; both types are non-generic): two calls on one value return the same ledger (`core::ptr::eq` on the returned references; the same `Accounting` variant and the same pointer). The basis `instantiated-kani@method` is extended to admit exactly these two methods (specification pinned, harness names pinned, a body-mutation control detected), in the same way as the `LedgerCell` rows. The simple policies (`Budget`, `Unmetered`, `ConcurrentBudget`, `&P` of these) get the same fact from Kani harnesses too, if cheap; otherwise they are listed as not covered | Rule text revised ("Per-method instantiated Kani", "Pinned ownership induction" (c)); implementation in step 2 below |
| 2 | Condition (b), the token part, is not checked by text pattern alone. The owner's charge fields (pointer, layout or byte count, policy) are a Box owner invariant proved like the existing `instantiated-kani` owner closure: the writer set of the fields is pinned by the scanner, and actual-Rust Kani harnesses show that every constructor establishes "the policy's ledger was charged exactly `layout.size()` bytes (committed) for this owner's allocation before the fields are set", that every writer and transfer preserves it (same policy, same bytes), and that every release (the `Drop` guards, `into_inner`, conversions that free) returns exactly `layout.size()` to the same ledger. Instantiations as the existing closure rules allow (zero-sized and sized elements), named with each row | Rule text revised ("Pinned ownership induction" (b)); implementation in step 3 below |
| 3 | The remaining trusted facts of `pinned-ownership-induction` are only: Rust move semantics, at-most-once `Drop` and private-field visibility (compiler); the projection `owner-credit.verus.rs` for the ledger sum (stated as a projection); and the already-reported bases it rests on (`instantiated-kani@method`, `relaxed-projection`). Public `unsafe` entry points and macros that expand at user sites stay excluded (trust-boundary only if they match the fixed list, otherwise stated) | Rule text revised ("Trusted and stated with every such row", "Excluded") |
| 4 | Whether rows of this basis block completion is not yet decided: the certificate reports the basis under its own name and count. How completion is computed for the other bases does not change | Superseded by the fourth set below (the "pending" effect was never implemented in the certificate) |

The pilot stays on Box (the owners `Box`, `Buffer`, the Box slice `IntoIter`,
`AllocationGuard` and `CallRelease`) and stops after it; Vec and the other
owners are not started.

### Charge ownership: owner decision of 2026-11-30, fourth set (completion effect)

| # | Decision (2026-11-30) | Status |
| --- | --- | --- |
| 1 | Completion effect of `pinned-ownership-induction`: a row of this basis does not block completion only if everything it relies on is either (1) guaranteed by Rust itself (move semantics, at-most-once `Drop`, private-field visibility) or (2) proved (Verus direct-source, actual-Rust Kani under the approved bases). If a row relies on anything built here that is not proved (for example the `owner-credit.verus.rs` projection, or a check done only by text pattern), it blocks completion: such rows stay `premise-stated-not-proved`; there is no separate non-blocking class for them | Rule text revised ("What a row relies on, and completion"); replaces "Completion effect: pending owner decision" |
| 2 | For the ledger sum, cite the direct product-source Verus proofs (targets `local-budget` and `concurrent-budget`: the ledger word equals the sum of the live tokens and is at most the limit) instead of the `owner-credit` projection wherever that suffices; a row that still needs the projection stays stated | Rule text revised: the projection is no longer cited by the basis; (b) and (c) need only the direct targets for the ledger sum |
| 3 | The scanner that pins the writer set is the same mechanism the existing `instantiated-kani` owner closure uses; keep it as that and state this in the rule text | Stated in the rule text |
| 4 | Do not change completion handling of any other basis; continue the plan otherwise unchanged | Recorded |

### Step 2: policy determinism by `instantiated-kani@method` (2026-11-30)

Condition (c) of `pinned-ownership-induction`, decision 1 of the third set.

**Harnesses** (`src/budget/owned_proofs.rs`, `#[cfg(kani)]` module of
`src/budget/owned.rs`; run by `scripts/verify_budget_native.py`): six
actual-Rust Kani harnesses on the real `budget` methods. Each calls `budget`
twice on one policy value with, between the calls, a ledger transition (a
reservation over an arbitrary byte count that is cancelled, committed and
dropped, or committed and retained) and, where the policy has one, a
`try_clone`; it asserts the same `Accounting` variant with the same pointer
(`core::ptr::eq`), and for the owning policies equality with `ledger()`.
Inputs are `kani::any()` (limits, byte counts, branch choices); no
`kani::assume`. Harnesses that pass through a fallible construction
(`OwnedBudget::try_new`, `OwnedConcurrentBudget::try_new`) carry a
`kani::cover!` on that path, and `verify_budget_native.py` requires every cover
property of them satisfied.

| Harness | Policy | Basis use |
| --- | --- | --- |
| `owned_budget_names_one_ledger_on_every_call` | `OwnedBudget` | `instantiated-kani@method` (`OwnedBudget::budget`) |
| `owned_concurrent_budget_names_one_ledger_on_every_call` | `OwnedConcurrentBudget` | `instantiated-kani@method` (`OwnedConcurrentBudget::budget`) |
| `budget_and_unmetered_name_one_ledger_on_every_call` | `Budget` (both variants), `Unmetered` | fact (c) only |
| `concurrent_budget_names_one_ledger_on_every_call` | `ConcurrentBudget` | fact (c) only |
| `reference_policies_name_one_ledger_on_every_call` | `&Budget`, `&OwnedBudget` | fact (c) only |
| `reference_concurrent_policies_name_one_ledger_on_every_call` | `&ConcurrentBudget`, `&OwnedConcurrentBudget` | fact (c) only |

`&P` is covered for the four listed `P`; `&&P` and `&Unmetered` are not
separately harnessed (`&P::budget` is the pinned text `P::budget(self)`).

**Pins** (`scripts/policy_spec.py`): the two real methods and the `ledger`
getters; the writers of the field `inner` (only the `try_new` and `try_clone`
literals, no `&mut`, assignment, `swap` or `replace`); the four simple
`budget` implementations; the `Sealed` list of `AllocationPolicy` (six
implementations, all in the `budget` module, so the policy set is closed);
the harness set, each harness's assertions (whitespace removed) and its cover
count; the helper `same`; no `kani::assume`/`any_where` in the module.

**Basis** (`scripts/premise_status.py`): `ROW_KANI['src/budget/owned.rs']`
with the two `@method` harnesses and the control `owned-budget-changed`;
`METHOD_SPECS` maps each `ROW_KANI` file to its pinning check;
`check_method_kani` (called by `check_row_bases`) checks every `ROW_KANI`
entry against its check; `method_admits` admits exactly `(OwnedBudget,
budget)` and `(OwnedConcurrentBudget, budget)`; `policy_determinism(verified)`
is the fact (c) for step 3 (all six harnesses and the control verified). No
certificate row is in `src/budget/owned.rs`, so no row moves in this step.

**Control** (`verify_budget_native.py --mutations`, isolated from the two
earlier mutations of the copy): the real `OwnedBudget::budget` returns
`Accounting::Unmetered`; `owned_budget_names_one_ledger_on_every_call` fails,
every failure an assertion `matches!` of `src/budget/owned_proofs.rs`.
Refusal controls (`scripts/test_verify.py`,
`LedgerBasisTests.test_policy_spec_pin_refuses_each_defect`): a changed
`budget` body, a changed `ledger` getter, a new writer of `inner`, a weakened
assertion, a `kani::assume`, a removed cover, a new `Sealed` implementation;
`@method` on `OwnedBudget::limit`, `OwnedBudget::reserve` and `Budget::budget`
refused; a `ROW_KANI` control other than the pinned one refused; fact (c)
false when any harness or the control is missing.

**First failure.** `bash scripts/verify.sh` (quick) failed at `format` on the
new proof file (rustfmt layout); the file was formatted and the assertion pins
of `policy_spec.py` now compare balanced `assert!(..)` expressions with
whitespace removed instead of source lines; the check list was rerun from the
start.

**Machine code.** Product file touched: `src/budget/owned.rs` (a
`#[cfg(kani)]` module declaration). Rule F (2) as before (`git archive
72c1872` and this tree in the same directory): byte-identical by `cmp` for all
five executables, `codegen_diff.py` 691, 834, 706, 645 and 573 bodies with 0
differing.

**Checks** (2026-11-30, all fresh on the final tree of this step, run one at a
time after the formatting fix):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity | five executables byte-identical, 0 differing bodies | 43 s |
| `python3 scripts/verify_direct_verus.py` (all 34 targets, `--no-cheating`) | PASS; `local-budget` 348, `concurrent-budget` 334 | 6 min 11 s |
| `scripts/verify_direct_verus.py --target local-budget --mutations` | PASS; 5 controls detected | 59 s |
| `python3 scripts/verus_std_specs.py --controls` | 13 controls refused | 1 s |
| `python3 tools/verifast/check.py --offline` | ALL PASSED | 32 s |
| `scripts/ledger_cell_spec.py`, `scripts/ledger_atomic_spec.py`, `scripts/policy_spec.py` | exit 0 | under 1 s each |
| `python3 scripts/test_verify.py` | 93 tests, OK | 3 min 10 s |
| `bash scripts/verify.sh` (quick) | PASS | 4 min 38 s |
| `cargo test --locked --offline` (default; `--all-features`) | 450 passed, 0 failed; 462 passed, 0 failed | 39 s; 19 s |
| loom (`tools/shared-loom`, `--test concurrent`, `--cfg jzap_loom --cfg jzap_small_counts`) | 12 passed, 0 failed | 4 s |
| `python3 scripts/verify_budget_native.py --mutations` | PASS, 14 harnesses, 3 controls (`owned-budget-changed` new) | 2 min 47 s |
| `python3 scripts/verify_shared.py` | PASS, 186 shared source bindings | 57 s |
| `python3 scripts/verify_wrapping_memory.py --mutations` | exit 0; 53 calls: 30 established, 1 pinned-drop-model, 22 stated (unchanged) | 11 min 43 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0 | 24 min 9 s |

Not run: the full certificate campaign (`scripts/verify_panic_paths.py`).

### Step 3: Box pilot of `pinned-ownership-induction` (2026-11-30)

Conditions (a) and (b) for the Box owners, with (c) from step 2. The pilot
stops here; Vec and the other owners are not started.

**Harnesses** (`src/boxed/charge_proofs.rs`, a `#[cfg(kani)]` module of
`src/boxed.rs`; run by `scripts/verify_budget_native.py`): 14 actual-Rust Kani
harnesses on the real product functions with the real ledger (no stub). Each
builds a local ledger `MemoryBudget::new(kani::any())` and retains an
arbitrary prior charge (`reserve(kani::any())`, committed and retained when
admitted), then runs the function and asserts, through the ledger's committed
bytes: on success the bytes grew by exactly the owner's bytes
(`size_of::<T>()`, or `N * size_of::<T>()` for slices, also checked against
`Box::allocation_layout`) and the owner's policy names the same ledger
(`Accounting::same_domain`); on failure the ledger is unchanged; and after the
owner (or the guard on an initializer error) is dropped, the committed bytes
are back at their start. Initializer callbacks assert the charge while they
run; initializer failures are chosen by `kani::any()`. No `kani::assume` or
`any_where`; each harness has `#[kani::unwind(5)]` (Kani's unwinding
assertions stay on, so the bound is checked, not assumed: the CAS loop of
`ConcurrentMemoryBudget::reserve` is reached symbolically through the
`Accounting` dispatch and the bound makes symbolic execution terminate) and
its cover properties must all be satisfied (`covers_satisfied`).

| Harness | Product functions | Instantiations |
| --- | --- | --- |
| `box_try_new_in_local` | `Box::try_new_in` | `T = ()`, `u64`; `Budget::Limited` |
| `box_try_new_in_owned` | `Box::try_new_in` | `T = ()`, `u64`; `OwnedBudget` (its own ledger, arbitrary limit and prior charge) |
| `box_try_init_in_local` | `Box::try_init_in` (success and initializer error) | `T = ()`, `u64`; `Budget::Limited` |
| `box_try_clone_local` | `Box::try_clone` (the copy-witness path) | `T = ()`, `u64`; `Budget::Limited` |
| `box_try_new_uninit_and_zeroed_in_local` | `Box::try_new_uninit_in`, `try_new_zeroed_in` | `T = ()`, `u64`; `Budget::Limited` |
| `box_try_from_std_in_local` | `Box::try_from_std_in` | `T = ()`, `u64`; `Budget::Limited` |
| `box_slice_empty_in_local` | `Box<[T]>::empty_in` | `T = ()`, `u64`; `Budget::Limited` |
| `box_slice_try_init_slice_in_local` | `try_init_slice_in` (error at an arbitrary index) | `[()]` length 3, `[u64]` lengths 0, 1, 3; `Budget::Limited` |
| `box_slice_try_copy_from_slice_in_local` | `try_copy_from_slice_in` | `[(); 3]`, `[u64; 0]`, `[u64; 1]`, `[u64; 3]`; `Budget::Limited` |
| `box_slice_try_new_uninit_and_zeroed_slice_in_local` | `try_new_uninit_slice_in`, `try_new_zeroed_slice_in` | lengths as above; `Budget::Limited` |
| `box_slice_try_from_std_vec_in_local` | `try_from_std_vec_in` | `Vec<()>` len 3 cap 3; `Vec<u64>` (len, cap) = (0, 0), (1, 3), (3, 3); `Budget::Limited` |
| `buffer_push_and_drop_local` | `Buffer::new`, `push` (`reserve`), `Drop` | `T = ()` arbitrary hints; `T = u64` hints 1 then 3; `Budget::Limited` |
| `buffer_push_and_finish_local` | `Buffer::push`, `finish` (shrinking `reallocate`, `Box::from_raw_parts`) | `T = ()` arbitrary hint; `T = u64` hint 3; `Budget::Limited` |
| `buffer_append_and_finish_local` | `Buffer::append`, `finish` | `T = ()`, `u64` (two values); `Budget::Limited` |

Not covered (listed, not claimed): `ConcurrentBudget` and
`OwnedConcurrentBudget` as the Box policy (a harness over the concurrent
ledger did not finish within the probe's time: the CAS loop; not retried with
a bound for this pilot), `&P` policies, unsized `T` other than slices, and
sized Buffer runs with symbolic hints (CBMC ran out of memory on a shrinking
`finish` after two symbolic pushes; the listed hints are fixed).

**Checker** (`scripts/charge_closure.py`; the mechanism of the
`instantiated-kani` owner closure: the scanner inventory of
`scripts/caller_bindings.py`, sha256 pins of the mapped items):

- (a): from the inventory's protocol `set` calls, the local ledger words are
  set only in `MemoryBudget::reserve`, `MemoryBudget::release`,
  `Reservation::commit`, the `Reservation` `Drop` body and its model, and
  created only by `MemoryBudget::new`; `used` is created only by the two
  `ConcurrentMemoryBudget::new` forms; no assignment, `&mut` borrow or pattern
  binding of a ledger word. Two supplementary fail-closed text checks cover
  channels the inventory does not record (a `LedgerCell::set`/`new` path call;
  an access of `occupied`/`available` other than `get`, `set`, `id`), and
  `scripts/ledger_atomic_spec.py` (the condition of `relaxed-projection`)
  pins every access of `used` to the wrapper's operations.
- (b): 89 charge sites (struct literals, `AllocationGuard` constructions,
  charge-field and whole-owner assignments, calls of `Box::from_raw_parts`
  and `Box::into_raw_parts` under every path in every file, `ptr::read` of a
  charge field, calls of the other public `unsafe` Box constructors, and the
  macro bodies). Each is in `SITES`: 22 to harnesses, 52 `open`, 15
  `excluded`. 16 functions are body-pinned (every harness-mapped function and
  every `CHARGE_ROWS` function); the 29 items of the proof file are pinned;
  the proof file holds no `kani::assume`, `any_where` or stub.

| Owner | Sites | Harness | Open | Excluded | Closed |
| --- | ---: | ---: | ---: | ---: | --- |
| `Box` | 75 | 13 | 48 | 14 | no |
| `Buffer` | 6 | 6 | 0 | 0 | yes (with its harnesses verified) |
| `IntoIter` | 1 | 0 | 1 | 0 | no (built from an existing `Box`) |
| `AllocationGuard` | 6 | 3 | 3 | 0 | no (built in `Box::drop`, `into_inner`, the `IntoIter` `Drop`) |
| `CallRelease` | 1 | 0 | 0 | 1 | no (public `unsafe` constructor, macro only) |

(2026-12-01: `CallRelease::new` was removed. `CallRelease` is now 1 site,
`open`, built only by the safe `into_call_parts`; `Box` is 75 sites, 13
harness, 49 open, 13 excluded. See "Owner decision of 2026-12-01" below.)

`Box` is open for: library functions that consume an existing `Box`
(`into_inner`, `take`, `into_boxed_slice`, `write`, `try_into_array`,
`into_iter`, `into_bytes`, the `CStr`/`OsStr`/`Path` conversions, the
`try_clone_from` replacements, `Box::drop`), the conversions through
`from_utf8_unchecked`/`from_bytes_unchecked`, `Box::from_std`, and the
constructions from other owners (`Vec::try_into_boxed_slice`,
`String::try_into_boxed_str`, `Rc`/`Arc::try_from_box_with`,
`Vec::from_boxed_slice`), whose charge invariants are not in this pilot.

**Basis** (`scripts/premise_status.py`): `OWNERSHIP =
'pinned-ownership-induction'`, a disposition and a named basis of its own;
`charge_basis(contract, site, verified)` gives it to a row of the four credit
contracts in a `CHARGE_ROWS` function only when all of these are in the
verified set: the marker `charge-closure:checked` (added by
`scripts/source_certificate.py` after `charge_closure.report` passes on this
source), `direct:local-budget` and `direct:concurrent-budget` (the ledger
sum), the function's harnesses, the three Kani controls below, the four
`LedgerCell` `@method` harnesses and their control, and every harness and the
control of `policy_spec.py`; for a `consume` function (`Buffer::reserve`,
`finish`, `Drop`) also every harness of every `Buffer` site
(`charge_closure.closed`). The owner-credit projection is not consulted. It
does not block completion (fourth set of decisions); every row that does not
meet it stays `premise-stated-not-proved`. A row basis of `ROW_BASES` takes
precedence (`storage::deallocate` stays `direct-source`).

**Controls.**

| # | Control | Mechanism | Result |
| --- | --- | --- | --- |
| 1 | new writer of a charge field (`self.layout = ..` in `Buffer::push`) | `charge_closure.controls` | refused: charge site without an entry |
| 2 | ledger word written outside the verified functions (`self.available.set(0)` in `MemoryBudget::limit`) | `charge_closure.controls` | refused: ledger word writer set changed |
| 3 | construction without a committed charge of the same bytes (`try_new_in` allocates against `Accounting::Unmetered`) | Kani, `verify_budget_native.py --mutations` (`charge-construct-other-accounting`) | detected: `assertion failed: committed(ledger) == ..` in the proof file |
| 4 | release of a different byte count (`Box::drop` uses `Layout::new::<u8>()`) | Kani (`charge-release-other-bytes`) | detected, as above |
| 5 | policy changed between allocation and release (`Box::drop` releases to `Accounting::Unmetered`) | Kani (`charge-release-other-policy`) | detected, as above |
| 6 | harness with a `kani::assume` | `charge_closure.controls` | refused: a charge harness restricts its inputs |
| - | changed constructor body | `charge_closure.controls` | refused: pinned function body changed |

Unit tests (`scripts/test_verify.py`, `LedgerBasisTests`):
`test_charge_basis_needs_every_proved_fact` (a create row and a consume row
get the basis; `Box::drop` and a row outside the table stay stated; each
required fact, when missing, leaves the row stated; one missing `Buffer`
harness leaves the consume row stated; `Box` is not closed),
`test_charge_closure_refuses_each_scanner_control`.

**Rows** (counted from the certificate's obligation table, see below):

| Contract | Box rows | Moved | Stayed | Moved rows (function: count) | Why the others stay |
| --- | ---: | ---: | ---: | --- | --- |
| `allocation_credit` | 24 | 24 | 0 | `try_new_in` 4, `try_init_in` 4, `try_clone` 4, `try_from_std_in` 3, `try_new_uninit_in` 1, `try_new_zeroed_in` 1, `try_init_slice_in` 1, `try_copy_from_slice_in` 1, `try_new_uninit_slice_in` 1, `try_new_zeroed_slice_in` 1, `try_from_std_vec_in` 3 | - |
| `reallocation_credit` | 3 | 3 | 0 | `Buffer::reserve` 1, `Buffer::finish` 1 (consume, `Buffer` closed), `try_from_std_vec_in` 1 (the unmetered shrink of the adopted std storage; its harness checks the whole function) | - |
| `released_credit` | 2 | 0 | 2 | - | `AllocationGuard::drop` (the guard is not closed: built in `Box::drop`, `into_inner`, the `IntoIter` `Drop`); `CallRelease::drop` (public `unsafe` constructor, macro only) |
| `transferred_credit` | 65 | 11 | 54 | `try_init_in` 1 (the guard), `try_new_uninit_in` 1, `try_new_zeroed_in` 1, `try_from_std_in` 1, `empty_in` 1, `try_init_slice_in` 1, `try_new_uninit_slice_in` 1, `try_new_zeroed_slice_in` 1, `try_from_std_vec_in` 2, `Buffer::drop` 1 | 22 rows consume an existing `Box`, `IntoIter` or guard, and those owners are not closed (`Box::drop`, the `IntoIter` `Drop`, `into_inner` 2, `take`, `into_boxed_slice`, `write`, `into_raw_parts`, `try_into_array`, `into_std_vec`, `into_bytes`, `into_std_string`, `Box<str>::try_clone_from`, `Box::into_std`, `into_pin`, `Pinned::as_ref`/`as_mut`/`into_std`, `try_into_bytes_with_nul`, `try_into_os_str`, `try_from_os_str`, `try_from_std_path_buf_in`); 11 rows are in public `unsafe` entry points (`from_raw_parts` 3, `from_raw`, the two `assume_init`, `from_utf8_unchecked`, `from_bytes_unchecked` 2, `CallRelease::new` 2); 6 rows are macro bodies (`box_call_once` 2, `box_unsize`, `pin_box_unsize`, `downcast`, `error_downcast`); 12 rows build the `Box` through a library call of `from_utf8_unchecked` or `from_bytes_unchecked`, which is not harnessed in this pilot (`Box<str>::empty_in`, `try_from_str_in`, `try_from_utf8`, `try_from_std_string_in` 2, the two `text.rs` collectors, `try_from_c_str_in`, `try_from_bytes_with_nul`, `try_from_os_str_in`, `try_from_std_os_string_in` 2); 3 rows adopt a std `Box` without a budget (`Box::from_std`, `Pinned::from_std` 2) |

(2026-12-01: the 2 `CallRelease::new` rows and the 2 `box_call_once` rows
were replaced by 3 rows in the safe `into_call_parts`, which stay stated; see
"Owner decision of 2026-12-01" below.)

The rows of public `unsafe` entry points would match the trust item "the
caller of a public `unsafe fn` meets its documented contract", but
`trust-boundary` is accepted per contract by `check_trusted`, and these
contracts also hold library rows; a row-level trust basis was not added
(decision needed, below).

**Certificate counts.** From the certificate's own `obligations` and
`obligation_counts` (local `target/verification/i16/unit2/charge/counts/counts.py`),
with fresh `owner-protocol` (with mutations), all 34 direct targets,
`budget-native` (with mutations, 28 harnesses, 6 controls), `shared` and the
charge closure of this tree; the `string`, `btree`, `btree-set`, `hash-map`,
`hash-set`, `binary-heap`, `vec-deque` and `scratch-slice` summaries reused
from earlier runs, with the VecDeque and HashMap harness names taken as
verified (their Kani runs were not repeated in this session), as in the
earlier count runs.

| Disposition | Before (step 2 tree) | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 125 | 125 |
| instantiated-kani | 38 | 38 |
| instantiated-kani@method | 4 | 4 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 1 | 1 |
| pinned-drop-model | 8 | 8 |
| relaxed-projection | 6 | 6 |
| pinned-ownership-induction | (none) | 38 |
| premise-stated-not-proved | 962 | 924 |
| unproved | 0 | 0 |
| total | 1,197 | 1,197 |

The full certificate campaign (`scripts/verify_panic_paths.py`) was not run;
no certificate was assembled.

**For the owner's attention.** The moved rows are bound, as before this step,
to the contracts of `tools/memory-proof/owner-credit.verus.rs`
(`allocation_credit`, `reallocation_credit`, `transferred_credit`); the basis
establishes their premise without that projection (ledger sum from the direct
targets, charge from the Kani harnesses), but the contract each row is bound
to is still the projection's. Whether that binding counts as "relying on the
projection" under the fourth set of decisions is not decided here; if it
does, these 38 rows must return to `premise-stated-not-proved` until they are
rebound to direct contracts. (The owner chose option C on 2026-11-30: the
contracts are proved over the product local ledger; see "Owner-credit
refinement" below.)

**Machine code.** Product file touched: `src/boxed.rs` (a `#[cfg(kani)]`
module declaration). Byte-identical by `cmp` for all five executables,
`codegen_diff.py` 691, 834, 706, 645 and 573 bodies with 0 differing.
`Tracked::assume_new` occurrences in `src`: 51 before and after.

**Checks** (2026-11-30, all fresh on the final tree of this step, one at a
time):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity | five executables byte-identical, 0 differing bodies | 37 s |
| `scripts/verify_direct_verus.py --target local-budget --mutations` | PASS; 5 controls detected | 64 s |
| `python3 scripts/verify_direct_verus.py` (all 34 targets, `--no-cheating`) | PASS; `local-budget` 348, `concurrent-budget` 334 | 6 min 5 s |
| `python3 scripts/verus_std_specs.py --controls` | 13 controls refused | 1 s |
| `python3 tools/verifast/check.py --offline` | ALL PASSED | 30 s |
| `ledger_cell_spec.py`, `ledger_atomic_spec.py`, `policy_spec.py` | exit 0 | under 1 s each |
| `python3 scripts/charge_closure.py --controls` | pass; 4 scanner controls refused | 5 s |
| `python3 scripts/test_verify.py` | 95 tests, OK | 2 min 59 s |
| `bash scripts/verify.sh` (quick) | PASS | 3 min 24 s |
| `cargo test --locked --offline` (default; `--all-features`) | 450 passed, 0 failed; 462 passed, 0 failed | 21 s; 19 s |
| loom (`tools/shared-loom`, `--test concurrent`) | 12 passed, 0 failed | 1 s |
| `python3 scripts/verify_budget_native.py --mutations` | PASS, 28 harnesses (14 charge), 6 controls detected | 4 min 58 s |
| `python3 scripts/verify_shared.py` | PASS, 186 shared source bindings | 58 s |
| `python3 scripts/verify_wrapping_memory.py --mutations` | exit 0; 53 calls: 30 established, 1 pinned-drop-model, 22 stated (unchanged) | 11 min 21 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0 | 24 min 32 s |

**First failures** (fixed without weakening, rerun): the charge harnesses
first ran with three policies in one harness and did not finish (stopped
after 15 minutes); one harness per policy fixed it, and the
`ConcurrentBudget` instantiation was dropped from the pilot (the CAS loop
unwound without bound). `box_try_clone_local` then unwound the same loop
through the `Accounting` dispatch; `#[kani::unwind(5)]` with Kani's
unwinding assertions on fixed it. A first count run showed no row moved
because the direct-Verus summary held only `local-budget` (the `--mutations`
run of one target overwrites it); the check order now runs the mutation run
first and the all-target run after it. The `pinned-ownership-induction`
entry of the count table in `test_certificate_rows_have_no_fixed_disposition`
was added.

**Decisions for the owner.**

1. Whether rows bound to `owner-credit.verus.rs` contracts may keep this basis
   (above).
2. A row-level `trust-boundary` for the rows inside public `unsafe` entry
   points (item "public-unsafe-caller"), or keep them stated.
3. The policy instantiations of (b): `Budget::Limited` everywhere and
   `OwnedBudget` for `try_new_in`; `ConcurrentBudget`/`OwnedConcurrentBudget`
   need a bounded-unwind harness of the concurrent ledger (not done).

### Owner-credit refinement (option C, owner decision of 2026-11-30)

The owner chose option C for decision 1 of step 3: prove that the projection
`tools/memory-proof/owner-credit.verus.rs` (its model `Ledger` with the maps
`pending` and `charged`, and the transitions `ledger_reserve`,
`ledger_commit`, `ledger_cancel` and `ledger_release` of
`tools/direct-verus/budget-ledger.rs`) is refined by the product's directly
verified local ledger ghost, so that the four credit contracts the rows are
bound to become theorems over the product ghost. Local ledger only; the
concurrent ledger was not attempted.

**Target.** `ledger-refinement` in `scripts/verify_direct_verus.py`: entry
`src/lib.rs` (the same product crate and the same `cfg(verus_keep_ghost)`
specifications that `local-budget` verifies), composition
`tools/direct-verus/ledger-refinement.rs`, `--no-cheating`. The composition
includes `budget-ledger.rs` and `owner-credit.verus.rs` by path, unchanged,
so the projection itself is verified again in this crate next to the
refinement.

**Abstraction.** `abs(budget, g, id)` maps the ghost `g: LedgerGhost` of a
real `MemoryBudget` to the model `Ledger { budget: id, limit:
budget.spec_limit(), occupied: g.occupied_value(), available:
g.available_value(), pending: credits(g.pending@, id), charged:
credits(g.charged@, id) }`, where `credits` keeps the key set and maps each
value `v` to `Credit { budget: id, bytes: v }`. A model key is the key of the
product `Token` (a `GhostPointsTo` of the `GhostMapAuth` `pending` or
`charged`); `credit_of(t, id)` is the model credit of a charge token. Key
uniqueness comes from the authority: a token is obtained only by an insert
into the authority (`add_pending`, `commit_pending`), and `t.agree(..)`
gives its membership and value. `id` is a ghost parameter naming the ledger
(the model's `budget` field; one value per `MemoryBudget`).

Lemmas (all proved, no `assume`): `credit_sum(credits(m, b), b) == sum(m)`
for every finite map; `abs` of a well-formed product ledger (`budget.wf(g)`)
is a well-formed model ledger (`abs_wf`); a well-formed model ledger is
determined by its budget, limit and two maps (`determined`); a live product
charge token is an owned credit of the abstraction (`token_owns`).

**Part 1, per step.** Each function calls the real product method and then,
in a proof block, the model transition on `abs(pre)` (Verus checks the
model's `requires` there) and proves `abs(post) == ` the value the model
function returned:

| Product step | Model transition | Key |
| --- | --- | --- |
| `MemoryBudget::reserve` (success) | `ledger_reserve` | the new reservation token's key; it is fresh in both maps |
| `MemoryBudget::reserve` (refusal) | identity (`abs(post) == abs(pre)`, `bytes > available`) | - |
| `Reservation::commit` | `ledger_commit` | the reservation token's key, kept by the charge token |
| `Reservation` `Drop` (pinned model `drop_model`) | `ledger_cancel` | the reservation token's key |
| `MemoryBudget::release` | `ledger_release` | the charge token's key |
| `Charge` `Drop` (pinned model `drop_model`) | `ledger_release` | the charge token's key |

**Part 2, the four contracts.** The `requires` and `ensures` of
`allocation_credit`, `reallocation_credit`, `transferred_credit` and
`released_credit` are spec predicates of the composition
(`<contract>_requires`, `<contract>_ensures`). Theorems:

| Theorem | Product calls | States |
| --- | --- | --- |
| `product_allocation_credit` | `reserve`, then `commit` (accepted) or the `Reservation` `Drop` model (refused) | both predicates of `allocation_credit` with `l = abs(pre)`, the key of the reservation token, `r = (abs(post), credit_of(charge token))` |
| `product_reallocation_credit` | `reserve` of the new bytes, then `commit` and `MemoryBudget::release` of the old charge token (accepted) or the `Reservation` `Drop` model (refused) | both predicates of `reallocation_credit` with `old = credit_of(old charge token)` |
| `product_transferred_credit` | none (a charge token moved to a new owner with the same policy and bytes) | both predicates of `transferred_credit` |
| `product_released_credit`, `refined_charge_drop` | `MemoryBudget::release`; the `Charge` `Drop` model | both predicates of `released_credit` |

Each theorem also calls the projection's contract itself on `abs(pre)`, so
the contract's `requires` are checked against the product state. A verified
client, `refinement_lifecycle`, opens a budget fresh from
`MemoryBudget::new` and calls an accepted allocation, a transfer, a
reallocation, a charge `Drop` model and a refused allocation, so the theorems'
`requires` are satisfiable (non-vacuity).

**Pin** (`scripts/ledger_refinement.py`, text only): the two model files are
included by path; the composition holds no `assume`, `admit`, `external`,
`external_body`, `assume_new` or `assume_specification`; each contract
predicate is the projection's clause list joined by `&&` (a clause with an
implication in parentheses), compared with whitespace removed, with the
contract's parameter names in order; each theorem states both predicates of
its contract in its `ensures`; each step calls its product method once and
its model transition with `determined`. Wired into
`scripts/source_certificate.py` (the marker `ledger-refinement:checked`
after the check passes) and `scripts/premise_status.py`
(`REFINEMENT_FACTS`: `charge_basis` now also needs `direct:ledger-refinement`
and the marker).

**Product files (cfg-only, rule F).** The product ghost did not refine the
model as it stood: `Reservation::commit` removed the reservation key and
inserted the charge under a fresh key (`remove_pending`, `add_charge`), while
`ledger_commit` keeps the key; and the `ensures` of `reserve` and `commit`
gave only the sums, not the map shape. Changed, all under
`cfg(verus_keep_ghost)` (absent from every other build):

- `src/budget/ledger_ghost.rs`: `ghost_wf` also states that the key sets of
  `pending` and `charged` are disjoint (the model's `wf` has this); new
  `LedgerGhost::commit_pending` (deletes the reservation token and inserts a
  charge of the same key and bytes into `charged`); `add_pending` and
  `add_charge` state the key (`next`) and the map after the insert.
  `add_charge` is no longer called by the product; it is used by the
  control below.
- `src/budget.rs`: `reserve` (success) also ensures that the new key was in
  neither map and the `pending` map after the insert; `commit` uses
  `commit_pending` and also ensures that the charge token has the
  reservation's key and the `charged` map after the insert;
  `MemoryBudget::ledger_balance` also ensures `g.ghost_wf()` (the predicate
  `MemoryBudget::wf` is closed outside `budget`).

No product statement, no non-ghost argument and no `Drop` body changed; the
`Drop` bodies and their models are unchanged (`scripts/pinned_drop.py`
passes with its pins unchanged). The VeriFast subset was updated: the pinned
sha256 of `src/budget.rs`, the dropped line ranges (shifted by four lines,
the `verus!` block re-pinned after review), and the same three `cfg_attr`
specification and `proof!` edits in
`tools/verifast/proofs/budget/verified/budget.rs`.

**What it proves.** For the local ledger: every product ledger step above,
under its verified `requires`, is the corresponding model transition on the
abstraction, with the model key equal to the product token key; and the
`requires` and `ensures` of the four credit contracts hold over the product
ghost for real product calls. So a row bound to one of these contracts, whose
ghost ledger and charge token are those of a local `MemoryBudget`
(`Budget::Limited`, `OwnedBudget`), relies on the product proof, not on the
projection.

**Trusted boundary.** Verus, vstd (including `GhostMapAuth` and
`GhostPointsTo`) and the source-checked core specifications of
`tools/direct-verus/std-specs.rs`, as for `local-budget`; the correspondence
of the Verus-form `LedgerCell` to the real build
(`instantiated-kani@method`); the pinned `Drop` models
(`pinned-drop-model`) for the cancel and charge-release steps; the pin of
the contract predicates is a text comparison with the projection (the
predicates themselves are verified). The refinement says nothing about which
ghost ledger and token an unverified call site holds: at the 51
`Tracked::assume_new()` sites that link is condition (a)/(b) of
`pinned-ownership-induction`, unchanged.

**Controls.**

| # | Control | Mechanism | Result |
| --- | --- | --- | --- |
| 1 | commit without moving the reservation key into `charged` (the product commit before this step: `remove_pending` and `add_charge`, `commit` `ensures` without the key and map clauses) | `ledger_refinement.py --controls` | `local-budget` passes on the mutated tree (349); `ledger-refinement` fails, every error in the composition (`refined_commit`: the charge key and `determined`) |
| 2 | product release of different bytes (`MemoryBudget::release` retires `bytes / 2`) | `verify_direct_verus.py --target ledger-refinement --mutations` (`refinement-product-release-bytes`) | detected (postcondition of `release` in `src/budget.rs`) |
| 3 | release of different bytes at the refinement (`budget.release(0, ..)` for a charge token of `bytes`) | `refinement-release-other-bytes` | detected (`release`'s `requires`) |
| 4 | commit compared with the cancel transition | `refinement-commit-as-cancel` | detected (`determined`) |
| 5 | `abs` maps `available` to the `occupied` word | `refinement-abs-available` | detected (`abs_wf`, the steps) |
| 6 | `credit_of` with 0 bytes | `refinement-abs-charge-bytes` | detected (`token_owns`) |
| 7 | a contract predicate, the projection, the include, an `assume`, a theorem's `ensures` or a step's model call changed | `test_verify.py`, `test_ledger_refinement_pin_refuses_each_defect` | refused (7 cases) |

**Rows.** No row moved and none moved back. The 38 rows of
`pinned-ownership-induction` (24 `allocation_credit`, 3
`reallocation_credit`, 11 `transferred_credit`, all Box owners) have only
local instantiations (`Budget::Limited`, and `OwnedBudget` for `try_new_in`);
the concurrent policies were not covered by the pilot. Their contracts are
now proved over the product local ledger, so they keep the basis, now with
`direct:ledger-refinement` and the pin among its required facts. The two
`released_credit` Box rows stay stated for the reasons of step 3.

**What remains.** The concurrent ledger (`ConcurrentMemoryBudget`, targets
`concurrent-budget` and `relaxed-projection`) is not refined; a row whose
instantiation names a concurrent policy would rely on the unrefined
projection and does not get the basis. The link from an owner's charge
fields to the live token at an unverified site is not proved by this step
(condition (b) of the basis, by Kani harnesses for the listed
instantiations). `preserved_credit`, `same_size_reallocation` and
`release_other_owner` of the projection have no certificate rows and were
not restated.

**Certificate counts.** From the certificate's `obligations` and
`obligation_counts` (local `target/verification/i16/unit2/refine/counts/counts.py`,
the method of step 3 with the marker `ledger-refinement:checked` added after
`ledger_refinement.check` passes), with fresh `owner-protocol` (with
mutations, including `verify_wrapping_memory.py --mutations`), all 35 direct
targets, `budget-native` (with mutations) and the charge closure of this tree;
the `string`, `shared`, `btree`, `btree-set`, `hash-map`, `hash-set`,
`binary-heap`, `vec-deque` and `scratch-slice` summaries reused from earlier
runs, with the VecDeque and HashMap harness names taken as verified (their
Kani runs were not repeated in this session), as in the earlier count runs.

| Disposition | Step 3 | Now | Now without the refinement facts |
| --- | ---: | ---: | ---: |
| solver-and-source-connected | 125 | 125 | 125 |
| instantiated-kani | 38 | 38 | 38 |
| instantiated-kani@method | 4 | 4 | 4 |
| instantiated-kani+local | 39 | 39 | 39 |
| instantiated-kani+trust | 14 | 14 | 14 |
| trust-boundary | 1 | 1 | 1 |
| pinned-drop-model | 8 | 8 | 8 |
| relaxed-projection | 6 | 6 | 6 |
| pinned-ownership-induction | 38 | 38 | 0 |
| premise-stated-not-proved | 924 | 924 | 962 |
| unproved | 0 | 0 | 0 |
| total | 1,197 | 1,197 | 1,197 |

The moved rows are the same 38 as in step 3 (compared row by row). The full
certificate campaign (`scripts/verify_panic_paths.py`) was not run; no
certificate was assembled.

**Machine code.** Product files touched: `src/budget.rs` and
`src/budget/ledger_ghost.rs` (`cfg(verus_keep_ghost)` specifications and
`proof!` code only). Byte-identical by `cmp` for all five executables,
`codegen_diff.py` 691, 834, 706, 645 and 573 bodies with 0 differing.
`Tracked::assume_new` occurrences in `src`: 51 before and after.

**Checks** (2026-11-30, all fresh on this tree, one at a time; the documentation
was written after the first `verify.sh` and `test_verify.py` runs, which were
repeated on the final tree):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity | five executables byte-identical, 0 differing bodies | 38 s |
| `scripts/verify_direct_verus.py --target local-budget --mutations` | PASS, 349; 5 controls detected | 61 s |
| `scripts/verify_direct_verus.py --target ledger-refinement --mutations` | PASS, 366; 5 controls detected | 62 s |
| `python3 scripts/verify_direct_verus.py` (all 35 targets, `--no-cheating`) | PASS; `local-budget` 349, `concurrent-budget` 335, `ledger-refinement` 366 | 6 min 42 s |
| `python3 scripts/ledger_refinement.py --controls` | pins pass; control 1 detected (`local-budget` 349 passes, `ledger-refinement` fails in the composition only) | 23 s |
| `python3 scripts/verus_std_specs.py --controls` | 13 controls refused | 1 s |
| `python3 tools/verifast/check.py --offline` | ALL PASSED | 30 s |
| `ledger_cell_spec.py`, `ledger_atomic_spec.py`, `policy_spec.py` | exit 0 | under 1 s each |
| `python3 scripts/charge_closure.py --controls` | pass; 4 scanner controls refused | 5 s |
| `python3 scripts/test_verify.py` | 96 tests, OK | 3 min 2 s |
| `bash scripts/verify.sh` (quick) | PASS | 3 min 35 s |
| `cargo test --locked --offline` (default; `--all-features`) | 450 passed, 0 failed; 462 passed, 0 failed | 40 s; 18 s |
| `python3 scripts/verify_budget_native.py --mutations` | PASS, 28 harnesses, 6 controls detected | 5 min 22 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0; 53 modular calls: 30 established, 1 pinned-drop-model, 22 stated (unchanged) | 25 min 10 s |

Not run: the full certificate campaign (`scripts/verify_panic_paths.py`),
`verify_shared.py` and loom (not rerun in this step; the `shared` summary
used by the counts is reused from step 3).

### Owner decision of 2026-12-01: `CallRelease::new` removed

(`into_call_parts` below was later replaced by `call_with`; see "Owner decision
of 2026-12-01: `into_call_parts` replaced by `call_with`".)

`CallRelease::new` (`src/boxed/call.rs`) was a `#[doc(hidden)] pub unsafe fn`
whose safety promise (the guard owns exactly the charge of an allocation moved
into a std `Box`, and that allocation is freed before the guard drops) was not
in the public manual; only the exported macro `box_call_once!` called it. The
owner decided on 2026-12-01 to remove it (option "나") rather than document
it. This is an approved product API change, separate from the proof work.

**Change.** `CallRelease::new` is gone; `CallRelease` keeps its private fields
`policy` and `bytes` and its `Drop`. A safe library function builds it:

```rust
#[doc(hidden)]
pub fn into_call_parts<T: ?Sized, P: AllocationPolicy>(
    this: Box<T, P>,
) -> (CallRelease<P>, StandardCallOwner<T>)
```

It computes `Box::allocation_layout(&this).size()`, splits the owner with
`Box::into_raw_parts`, builds `CallRelease { policy, bytes }` and adopts the
pointer with `alloc::boxed::Box::from_raw` (the same reasoning as
`Box::into_std` for the unmetered owner: identical global allocation layout,
ownership transferred once). `box_call_once!` now binds
`let (__release, __owner) = into_call_parts($value);`, coerces `__owner` to
`StandardCallOwner<dyn FnOnce(_, ..) -> _ + '_>` (an unsizing coercion) and
calls it. The macro expansion holds no `unsafe` block. The release is declared
before the callable, so the callable's storage is freed by the std owning call
(or by the drop of the callable when an argument expression or the callable
unwinds) before the charge is released, as before. A scratch program with a
recording global allocator observed, on this tree and on `4b1c994`, the
ledger's `occupied` still at the callable's 24 bytes when its storage was
freed and 0 afterwards, on the normal return, on a panicking argument and on a
panicking callable.

`into_call_parts` is safe, so safe code can call it directly and drop the
release before the std owner. That ends jzap's accounting for the allocation
while the allocation lives on, as the existing safe `Vec::into_std` does
(`src/vec/ownership.rs`, "Explicitly end jzap's accounting"); it does not
affect memory safety and keeps `occupied + available <= limit`.

**Scanners and pins.**

| File | Change |
| --- | --- |
| `scripts/charge_closure.py` | `CallRelease` constructor site: now `into_call_parts` (`CallRelease{policy,bytes}`), `open` ("built from an existing Box, whose owner is not closed"); new `Box` extraction site `into_call_parts` (`Box::into_raw_parts`), `open`; the `box_call_once` macro site is gone (the body names no charge constructor); the macro detection pattern names `CallRelease` instead of `CallRelease::new` |
| `scripts/caller_bindings.py` | the `('CallRelease','new')` factory is removed; a `CallRelease` literal is accepted only in `into_call_parts` with `policy`, `bytes` and binds `transferred_credit`; the macro-text pins are replaced by pins of the `into_call_parts` body (bytes from `allocation_layout`, one split, one literal) and of the macro's `let (__release, __owner) = ..into_call_parts($value);`; `crate::boxed::CallRelease::new` and `crate::boxed::StandardCallOwner::from_raw` are removed from the allowed unsafe calls |
| `scripts/callsite_projection.py` | the same two calls removed from its allowed set |
| `scripts/check_unsafe_inventory.py` | blocks 608 to 607 (`G12` 2 to 1), ordinary unsafe signatures 118 to 117, macro unsafe blocks routed to the expansion test 7 to 5, expansion marker `::jzap::boxed::into_call_parts` instead of the two removed calls |
| `scripts/verify_owner_protocol.py`, `scripts/source_certificate.py` | owner unsafe callers 181 to 180 (two macro blocks became one library block) |

**Charge closure** (`scripts/charge_closure.py --controls`): 89 sites, 22
harness, 54 `open`, 13 `excluded` (before: 52 `open`, 15 `excluded`).

| Owner | Sites | Harness | Open | Excluded | Closed |
| --- | ---: | ---: | ---: | ---: | --- |
| `Box` | 75 | 13 | 49 | 13 | no |
| `CallRelease` | 1 | 0 | 1 | 0 | no (built from an existing `Box`) |

The other owners are unchanged.

**Rows.** From the certificate's own `obligations` and `obligation_counts`
(local `target/verification/i16/unit2/callrelease/counts/`, the same method
as "Owner-credit refinement": before on a copy of `4b1c994` with the
owner-protocol summary of that tree, after on this tree with the fresh
owner-protocol summary and the fresh all-target direct-Verus summary; the
other area summaries reused as there):

| `src/boxed/call.rs` rows | Before | After | Disposition |
| --- | --- | --- | --- |
| `released_credit` | `CallRelease::drop` 1 | `CallRelease::drop` 1 | `premise-stated-not-proved` |
| `transferred_credit` | `CallRelease::new` 2 (fields `policy`, `bytes`; a public `unsafe` entry point), `box_call_once` 2 (the two macro `unsafe` blocks) | `into_call_parts` 3 (fields `policy`, `bytes`; its `Box::from_raw` block) | `premise-stated-not-proved` |

None of these rows moves. `into_call_parts` consumes an existing `Box`, so
its `transferred_credit` rows are in the group "consume an existing `Box`"
and need the `Box` owner closed; `CallRelease::drop` needs `CallRelease`
closed, which needs the same. `Box` is not closed (48 `open` sites of the
pilot plus this one), so the rows stay stated under the existing rules. They
are no longer rows of a public `unsafe` entry point or of a macro body, so
decision 2 of step 3 (a row-level `trust-boundary` for public `unsafe` entry
points) no longer concerns them.

| Disposition | Before (`4b1c994`) | After |
| --- | ---: | ---: |
| pinned-ownership-induction | 38 | 38 (the same rows) |
| premise-stated-not-proved | 924 | 923 |
| other dispositions | 235 | 235 (unchanged) |
| total | 1,197 | 1,196 |

`Box` rows of the four credit contracts: 94 to 93 (`transferred_credit`
stated 54 to 53).

**Machine code.** Product files touched: `src/boxed/call.rs`, `src/boxed.rs`
(the re-export). The five benchmark executables against `72c1872`:
byte-identical by `cmp`, `codegen_diff.py` 691, 834, 706, 645 and 573 bodies
with 0 differing (none of them uses `box_call_once!`).

**Checks** (2026-12-01, fresh on this tree, one at a time):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity (five executables vs `72c1872`) | byte-identical, 0 differing bodies | 29 s |
| `cargo test --test box_complete --test unsafe_paths --all-features` | 31 and 11 passed | under 1 min |
| `cargo test --locked --offline` (default; `--all-features`) | 450 passed, 0 failed; 462 passed, 0 failed | under 1 min each |
| Miri, strict provenance, Tree Borrows and i686 (`verify.sh --area box --test-target box_complete`) | PASS, 31 tests in each mode | 57 s |
| Miri, the same three modes (`verify.sh --area foundation --test-target unsafe_paths`) | PASS, 11 tests in each mode | 7 s |
| `panic=abort` release run of `examples/abort_failure.rs` | exit 0 | 6 s |
| `python3 scripts/check_box_compatibility.py` | 14 expected compiler outcomes confirmed | 5 s |
| `python3 scripts/charge_closure.py --controls` | pass; 4 scanner controls refused | 4 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0; `source_closure_complete` true, 180 unsafe callers; 64 mutations detected | 16 min 17 s |
| `python3 scripts/verify_direct_verus.py` (all 35 targets) | PASS; `local-budget` 349, `concurrent-budget` 335, `ledger-refinement` 366 | 4 min 23 s |
| `python3 tools/verifast/check.py --offline` | ALL PASSED | 35 s |
| `python3 scripts/check_link_exits.py` (four profiles) | product: retained panic call sites release 6, release-lto 9, release-checked 6, debug 81, the same functions and targets as the earlier run `target/verification/i16/final/link` (commit `a1af8a5`); all controls detected | 4 min 52 s |
| `bash scripts/verify.sh` (quick: runner, format, tests, clippy) | PASS (`test_verify.py` 96 tests OK) | 2 min 22 s |
| `bash scripts/verify.sh --check docs` | PASS | 3 s |
| `python3 scripts/check_unsafe_inventory.py` | the census (607 blocks, 117 signatures), the expansion markers and the 5 routed macro blocks pass; the script then stops at `assert len(shared_bindings())==172` (`shared_bindings` returns 186, the same on `4b1c994`; not changed here) | 24 s |

Not run in this step: the full certificate campaign
(`scripts/verify_panic_paths.py`), `verify_budget_native.py`,
`verify_shared.py`, loom and `verify_wrapping_memory.py`.

### Stale shared-binding count in the unsafe inventory, fixed (2026-12-01)

`scripts/check_unsafe_inventory.py` asserted `len(shared_bindings())==172`,
the count of the initial snapshot `59f729b`. Two issue #16 commits added
reviewed bindings to `scripts/shared_bindings.py` (each body pinned in
`PHASES`) without updating that count, so the inventory check failed from
`03819df` on:

| Commit | Count | Added bindings |
| --- | ---: | --- |
| `59f729b` | 172 | – |
| `03819df` | 177 | 5 `LedgerCell` forwarding bodies (`new`, `get`, `set`, two `Debug`) |
| `5b1e87a` | 186 | 7 `LedgerAtomic` bodies (two `new`, `load`, `compare_exchange`, `fetch_sub`, two `Debug`) and the two concurrent `Drop` models |

The count was measured with `shared_bindings.check()` on an export of each
commit; the parent of `03819df` fails earlier in `check()` itself (its
`PHASES` does not yet pin `LedgerCell`). The assertion is now 186, with this
breakdown in a comment. Rerun after the fix: `check_unsafe_inventory.py` exit 0
(607 blocks, 117 + 2 signatures, 42 impls routed), `bash scripts/verify.sh
--check unsafe` PASS, `scripts/test_verify.py` 96 tests OK.

### Owner decision of 2026-12-01: `into_call_parts` replaced by `call_with`

`into_call_parts` (previous section) was safe and public, so safe code could
drop the returned `CallRelease` before the std `Box` and end jzap's accounting
while the allocation lived on. The owner chose the closure design (option B)
on 2026-12-01 to narrow this, then approved the documented differences below
(temporaries: option 1; argument count: binding eight arguments per recursion
step, option B-2). This is an approved product API change, separate from the
proof work.

**Change.** `into_call_parts` is removed; no public function returns a
`CallRelease`. A safe library function lends the std owner to a closure:

```rust
#[doc(hidden)]
pub fn call_with<T: ?Sized, P: AllocationPolicy, R>(
    this: Box<T, P>,
    call: impl FnOnce(StandardCallOwner<T>) -> R,
) -> R
```

Its body is the old split with the release kept as a named local:
`let bytes = Box::allocation_layout(&this).size();`, `Box::into_raw_parts`,
`let _release = CallRelease { policy, bytes };`, the same
`alloc::boxed::Box::from_raw` block, then `call(owner)`. `_release` is declared
before the call, so it drops after `call` returns or unwinds, after the std
owning call (or the drop of the owner during unwinding) has freed the storage.
`CallRelease` is now created and dropped inside this one function. The
`CallRelease` type stays exported (`#[doc(hidden)]`) with private fields and no
constructor; no other API changed.

`box_call_once!(value; args...)` now expands to `let __value = value;`, then a
recursive `@bind` step that binds the arguments eight at a time (`__a0` ..
`__a7`) and one at a time for the remainder (`__argument`); names introduced by
different expansion steps are distinct by macro hygiene. The last step is

```rust
match (arg0, arg1, ..) {
    (name0, name1, ..) => $crate::boxed::call_with(__value, move |__owner| {
        let __callable: StandardCallOwner<dyn FnOnce(_, ..) -> _ + '_> = __owner;
        __callable(name0, name1, ..)
    }),
}
```

The argument expressions stay in the caller's scope (the match scrutinee), so
`?`, `return`, `break`, `.await`, borrows and coercions keep their meaning; the
closure only moves the bound values. The expansion has no `unsafe` block, the
`dyn FnOnce` selection workaround is kept, and nothing is allocated.

**Observable differences** (measured with Rust 1.95.0, scratch probes outside
the repository against `8eacd7b`, `4b1c994` and this tree):

| Behaviour | Before (`8eacd7b`, also `4b1c994`) | After |
| --- | --- | --- |
| Evaluation order | `value`, split, then arguments left to right | `value`, arguments left to right, then split inside `call_with` |
| Charge during argument evaluation | held (by the release guard) | held (by the jzap `Box`) |
| Argument panics | std owner dropped (frees storage), then the release | the jzap `Box` drops normally: value, storage, then the charge (`AllocationGuard` -> `storage::deallocate`) |
| Callable panics, normal return | storage freed, then the charge released | the same |
| Drop of an argument temporary (`Temporary(&budget).value()`, 24-byte metered callable) | sees `occupied` 24: the jzap tail temporaries (edition 2024) drop before the block's locals, so before `__release` | sees `occupied` 0: after the release |
| `box_call_once!(f; String::from("ab").as_str(), 3)` as a function's tail expression | E0716 (temporary dropped while borrowed) in edition 2021 and 2024 consumers | compiles, returns 5, in both editions |
| Argument count | unbounded by the macro (200 checked) | bounded by the calling crate's `recursion_limit`: 942 compile and 943 fail under the default 128; 2000 compile with `#![recursion_limit = "512"]` |

The temporaries difference is structural: argument temporaries must live
through the call, the call happens inside `call_with`, and the release is a
local of `call_with`, so the temporaries outlive the release. Evaluating the
arguments inside the closure (changes `?`/`return`/`.await`), binding them with
`let` (drops temporaries before the call and rejects the `.as_str()` case) or
returning the guard to the macro (hands it back to user code) would each undo a
requirement of this decision. The argument-count limit comes from
`macro_rules!`: distinct local names for a variable number of arguments need
recursion; eight arguments per step keep the depth at one eighth.

**Remaining limit.** `call_with` is public and safe. A closure that returns
the std owner (`call_with(b, |owner| owner)`) gets the allocation out while
`call_with` releases its charge, which ends jzap's accounting for a live
allocation. This is the capability class of the existing safe
`Vec::into_std` ("Explicitly end jzap's accounting"); it does not affect
memory safety and keeps `occupied + available <= limit`. User code can no
longer hold or drop the release itself; returning the owner from the closure
is the remaining way out.

**Proof impact.** None of the proved facts mentions the timing of user
destructors: the ledger invariant (`occupied + available <= limit`), the
release-after-free order (the release is a local of the function that frees
or lends the owner), and the `transferred_credit` / `released_credit`
premises concern the charge and the allocation, not argument temporaries.
`CallRelease` is now created and dropped inside `call_with`, but it is built
from an existing `Box`, so it does not close while the `Box` owner is open.

`scripts/charge_closure.py --controls` (fresh): 89 sites, 22 harness, 54
`open`, 13 `excluded`; 4 scanner controls refused. The same totals as before.

| Owner | Sites | Harness | Open | Excluded | Closed |
| --- | ---: | ---: | ---: | ---: | --- |
| `Box` | 75 | 13 | 49 | 13 | no |
| `CallRelease` | 1 | 0 | 1 | 0 | no (built from an existing `Box`) |

The two `call.rs` sites moved from `into_call_parts` to `call_with` (the
`CallRelease{policy,bytes}` constructor and the `Box::into_raw_parts`
extraction, both `open`). The macro body names no charge constructor, so the
macro is not a site, as before.

Certificate rows (the same method and summaries as the previous section, the
owner-protocol and direct-Verus summaries fresh; local
`target/verification/i16/unit2/callwith/counts/`):

| `src/boxed/call.rs` rows | Before (`8eacd7b`) | After | Disposition |
| --- | --- | --- | --- |
| `released_credit` | `CallRelease::drop` 1 | `CallRelease::drop` 1 | `premise-stated-not-proved` |
| `transferred_credit` | `into_call_parts` 3 | `call_with` 3 | `premise-stated-not-proved` |

Rows moved: 0. Totals unchanged: 1,196 rows, `pinned-ownership-induction` 38,
`premise-stated-not-proved` 923, `unproved` 0; `Box` rows of the four credit
contracts 93. Every other row line of the count output is identical.

**Scanners and pins.**

| File | Change |
| --- | --- |
| `scripts/caller_bindings.py` | the `CallRelease` literal is accepted only in `call_with`; the body pin now requires `let _release = CallRelease { policy, bytes };` after the two computations, the body to end with `call(owner)` and `_release` to appear once (not dropped early); the macro pin requires `let __value = $value;` and the match-bound `call_with(__value, move \|__owner\| ..)` |
| `scripts/charge_closure.py` | the `CallRelease` constructor site and the `Box` extraction site name `call_with` |
| `scripts/check_unsafe_inventory.py` | expansion marker `::jzap::boxed::call_with`; counts unchanged (607 blocks, 117 + 2 signatures, 42 impls, 5 routed macro blocks) |
| `scripts/source_certificate.py` | comment only; owner unsafe callers stay 180 (fresh owner-protocol summary: 180) |

**Test.** `tests/box_complete.rs`
`box_call_once_releases_the_charge_after_the_storage_is_freed` records, from a
`FaultAllocator` hook on the free of the callable's address
(`tests/common/mod.rs` `FREE_PROBE`), the ledger's `occupied` at the moment the
storage is freed: the callable's bytes are still charged at the free and 0
afterwards, on a normal return, a panicking argument and a panicking callable,
with exactly one free. It also pins the temporaries difference (0 after a normal
return or a panicking callable, still charged when an argument panics before the
split). Control: with `drop(_release)` moved before `call(owner)` the test
fails (`Some(0)` at the free instead of `Some(32)`).

**Machine code.** Product files touched: `src/boxed/call.rs`, `src/boxed.rs`
(the re-export). The five benchmark executables against `72c1872`:
byte-identical by `cmp`; `codegen_diff.py` 691, 834, 706, 645 and 573 bodies
with 0 differing. None of them instantiates `box_call_once!`: no benchmark
source names it and neither build has a symbol containing `call_with`,
`CallRelease` or `into_call_parts`.

The macro's own code was measured with a release probe outside the
repository (Rust 1.95.0, `-C symbol-mangling-version=v0`, the same flags for
each build, jzap by path from exports of `4b1c994` and `8eacd7b` and from this
tree): `#[inline(never)]` functions calling `box_call_once!` on a concrete
closure with captures (unmetered, and `Budget::Limited` with construction
inside the function), `dyn FnOnce` with 0, 1 (`Budget::Limited`), 2 and 9
arguments. (A separate `Unmetered` `dyn FnOnce` with 2 arguments is the same
type as the default, so it shares the 2-argument body.) `codegen_diff.py`
over the whole executables:

| Function | Instructions | vs `8eacd7b` | vs `4b1c994` |
| --- | ---: | --- | --- |
| concrete, unmetered | 15 | identical | identical |
| concrete, `Budget::Limited` | 21 | same instructions, two reordered | same instructions, two reordered |
| `dyn FnOnce()` | 27 | identical | identical |
| `dyn FnOnce(u64)`, `Budget::Limited` | 46 | same instructions, two loads swapped | identical |
| `dyn FnOnce(u64, u64)` | 29 | identical | identical |
| `dyn FnOnce` with 9 arguments | 47 | identical | identical |
| all other bodies | – | 529 identical | 530 identical |

The two differences, exactly:

- concrete, `Budget::Limited`: LLVM removed the allocation in all three
  builds (the only call is `__rust_no_alloc_shim_is_unstable_v2`); the
  reservation is `sub 24` from the ledger word at `0x10(%rdi)` and the release
  is `addq $0x18,0x10(%r15)`. Before, the release follows the result
  arithmetic `lea (%r14,%rbx,1),%rax; inc %rax`; now it precedes it. The same
  three instructions, the same memory access and no branch change.
- `dyn FnOnce(u64)`, `Budget::Limited`: the loads `mov 0x10(%rdi),%r12`
  (policy reference of the `Box`) and `mov 0x8(%r13),%rbx` (vtable size) are
  issued in the other order before the call. This tree's body is the same as
  `4b1c994`'s; `8eacd7b` had the other order. The deallocation call, the
  ledger updates (`sub %rbx,0x8(%r12)`, `add %rbx,0x10(%r12)`) and the unwind
  path are the same.

Which LLVM pass chooses these orders was not identified.

**Checks** (2026-12-01, fresh on this tree, one at a time):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity (five executables vs `72c1872`) | byte-identical, 0 differing bodies | 32 s |
| probe machine code (above) | 4 functions identical to both earlier trees; 2 reordered | – |
| `cargo test --test box_complete --test unsafe_paths` (default; `--features std`) | 31 and 11 passed; 32 and 11 passed | 2 s each |
| Miri, strict provenance, Tree Borrows and i686 (`verify.sh --area box --check miri --check miri-tree --check miri-32 --test-target box_complete`) | PASS, 32 tests in each mode | 44 s |
| Miri, the same three modes (`--area foundation --test-target unsafe_paths`) | PASS, 11 tests in each mode | 7 s |
| `panic=abort` release run of `examples/abort_failure.rs` (does not use the macro) | exit 0 | 2 s |
| `python3 scripts/check_box_compatibility.py` | 14 expected compiler outcomes confirmed | 1 s |
| `python3 scripts/charge_closure.py --controls` | pass; 4 scanner controls refused | 4 s |
| `python3 scripts/check_unsafe_inventory.py` | exit 0; 607 blocks, 117 + 2 signatures, 42 impls routed | 2 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0; `source_closure_complete` true, 180 unsafe callers; 64 of 64 mutations detected | 17 min 51 s |
| `python3 scripts/verify_direct_verus.py` (all 35 targets) | PASS; `local-budget` 349, `concurrent-budget` 335, `ledger-refinement` 366 | 4 min 59 s |
| `python3 tools/verifast/check.py --offline` | ALL PASSED | 22 s |
| `python3 scripts/check_link_exits.py` (four profiles) | exit 1 (product status `retained-exit-edge` in every profile, the same statuses as the reference run): retained panic call sites release 6, release-lto 9, release-checked 6, debug 81, the same functions, targets and locations as `target/verification/i16/final/link` (commit `a1af8a5`); all 8 controls detected | 5 min 10 s |
| `cargo test --locked --offline` (default; `--all-features`) | 451 passed, 0 failed; 463 passed, 0 failed | under 30 s each |
| `bash scripts/verify.sh` (quick: runner, format, tests, clippy) | PASS (`test_verify.py` 96 tests OK) | 2 min 24 s |
| `bash scripts/verify.sh --check docs` | PASS | 3 s |

The first runs of the box tests, Miri, the inventory, the charge closure and
the compatibility check were made before a comment-only edit of the
`box_call_once!` rustdoc and were run again afterwards; the table gives the
second runs (the same results). Not run in this step: the full certificate
campaign (`scripts/verify_panic_paths.py`), `verify_budget_native.py`,
`verify_shared.py`, loom and `verify_wrapping_memory.py`.

### Step 4: the Vec owner of `pinned-ownership-induction` (owner decision of 2026-12-01)

The owner decided on 2026-12-01 to continue the basis from the Box pilot, Vec
first. This step applies the method of step 3 unchanged to the Vec owner
(`src/vec.rs`, `src/vec/**`): the same conditions (a), (b) and (c), the same
checker (`scripts/charge_closure.py`), the same Kani runner
(`scripts/verify_budget_native.py`) and the same completion rule ("What a row
relies on, and completion"). No rule was changed.

**Owners and charge fields.**

| Owner | Charge fields | Bytes of the charge |
| --- | --- | --- |
| `Vec<T, P, L>` (`src/vec.rs`) | `ptr`, `cap`, `policy` | `cap.layout().size()` (`capacity * size_of::<T>()`; 0 for a zero-sized `T`) |
| `Allocation` (the release guard local to `Vec::drop`) | `.0`, `.1`, `.2` | `.1.size()` |

The fields of `Vec` are private to the `vec` module (`src/vec.rs` and its
child modules); `Allocation` is an item inside the body of `Vec::drop` and
cannot be named elsewhere (Rust visibility, a compiler item). `IntoIter`,
`Drain`, `ExtractIf`, `Splice` and the guards of `src/vec/edit.rs` hold a
`Vec` or `&mut Vec` and never write its charge fields; a whole-value exchange
of one of them is a site (below).

**Harnesses** (`src/vec/charge_proofs.rs`, a `#[cfg(kani)]` module of
`src/vec.rs`; run by `scripts/verify_budget_native.py` with the Box ones):
16 actual-Rust Kani harnesses on the real product functions with the real
ledger (no stub of `storage`, `budget` or the allocator calls). The local
ledger is `MemoryBudget::new(kani::any())` with an arbitrary prior retained
charge, as in step 3. A helper `charged(owner, ledger, base)` asserts the
charge invariant of a live owner: `layout().size() == capacity() *
size_of::<T>()`, `committed(ledger) == base + layout().size()` (`base` is the
start plus the charges of the other live owners of that ledger) and the
owner's policy names the ledger (`Accounting::same_domain`). It is asserted
after every step, on success and on refusal. Every harness drops what it
built (`Vec::drop`, which builds `Allocation`) and asserts the committed bytes
are back at their start. No `kani::assume` or `any_where`; Kani's unwinding
assertions stay on; every cover property must be satisfied.

| Harness | Product functions | Instantiations |
| --- | --- | --- |
| `vec_new_unmetered` | `Vec::new`, `try_push` | `T = ()`, `u64`; `Unmetered` (no charge: layout as above, nothing committed) |
| `vec_new_in_local` | `empty` (`new_in`, `with_limit_in`), `try_push`, `Drop` | `T = ()`, `u64`; `L = Unlimited`, `LengthLimit(any)`; `Budget::Limited` |
| `vec_try_from_std_in_local` | `try_from_std_in` (adoption: reserve, commit, retain) | std `Vec<()>` (len, cap) (3, 3); `Vec<u64>` (0, 0), (1, 3), (3, 3) with `LengthLimit(any)`; `Budget::Limited` |
| `vec_try_from_std_in_owned` | `try_from_std_in` | std `Vec<()>` (3, 3), `Vec<u64>` (1, 3); `OwnedBudget` (its own ledger, arbitrary limit and prior charge) |
| `vec_reserve_and_shrink_local` | `try_reserve_exact`, `try_reserve`, `try_shrink_to`, `try_shrink_to_fit` (`resize_storage`: allocate, growing and shrinking reallocate), `try_push` | `T = ()` arbitrary amounts; `T = u64` (exact, more, keep) = (1, 3, 1), (3, 0, 0); `Budget::Limited` |
| `vec_try_push_local` | `try_push` (`grow_for_push`: allocate, then reallocate) | `T = ()`; `T = u64` with `Unlimited` and `LengthLimit(1)`; three pushes; `Budget::Limited` |
| `vec_try_reuse_larger_buffer_local` | `try_reuse_larger_buffer` (the three `mem::swap` of the storage words) | `T = ()`, `u64`, lengths 1 and 2, one ledger; `Budget::Limited` |
| `vec_try_clone_from_equal_local` | `TryClone::try_clone_from` (copy in place) | `T = u64`, lengths (1, 1); `Budget::Limited` |
| `vec_try_clone_from_release_local` | `try_clone_from` (replacement, `mem::swap(self, ..)`, the old storage released) | `T = u64`, lengths (1, 0); `#[kani::unwind(6)]` |
| `vec_try_clone_from_charge_local` | `try_clone_from` (a charged replacement exchanged in) | `T = u64`, lengths (0, 1); `#[kani::unwind(6)]` |
| `vec_into_iter_try_clone_from_release_local` | `IntoIter::try_clone_from` (`mem::swap` of whole iterators) | `T = u64`, lengths (1, 0); `#[kani::unwind(8)]` |
| `vec_raw_parts_local` | `into_raw_parts` (charge kept, parts of the same bytes and ledger), then `from_raw_parts` back | `T = ()`, `u64`, length 1; `Budget::Limited` |
| `vec_into_std_local` | `into_std` (releases exactly the capacity bytes) | `T = ()`, `u64`, length 1; `Budget::Limited` |
| `vec_leak_local` | `leak` (charge kept, as documented), then raw recovery with the original capacity and ledger | `T = ()`, `u64`, length 1; `Budget::Limited` |
| `vec_try_into_flattened_local` | `try_into_flattened` (`into_raw_parts`, `Vec::from_raw_parts`) | `[(); 3]`, `[u64; 0]`, `[u64; 2]`, length 1; `Budget::Limited` |
| `vec_try_into_boxed_slice_local` | `try_into_boxed_slice` (shrinking `resize_storage`, `into_raw_parts`, `Box::from_raw_parts`) | `T = ()`, `u64` (exact capacity 3), length 1; `Budget::Limited`; the Box's `allocation_layout` and policy checked, the Box dropped |

Every harness has `#[kani::unwind(5)]` unless listed otherwise; the larger
bounds cover the `mem::swap` byte loops of a whole `Vec` (40 bytes) and
`IntoIter` (56 bytes), with the unwinding assertions on.

**Bounded or not covered** (listed, not claimed):

- `Vec::try_clone_from` with lengths (1, 1) and (1, 2) in one harness, and
  (1, 2) alone, ran CBMC out of memory (the machine's 15 GB); the
  replacement path is covered by the two halves (1, 0) and (0, 1) above.
- `IntoIter::try_clone_from` with lengths (1, 2) ran out of memory, and with
  (0, 1) ran out of memory with the default solver and with `kissat` (in the
  SSA post-processing, before the solver); only (1, 0) is covered: an empty
  replacement, the exchange and the release of the old storage. The charge of
  a non-empty replacement through this function is not covered by a harness.
- `ConcurrentBudget`, `OwnedConcurrentBudget` and `&P` policies, as in step 3.
- No harness for the functions that only call the harnessed transitions
  (`try_with_capacity_in`, `try_split_off`, `try_clone`, `try_clone_in`, the
  edit and conversion APIs): they are not sites; their storage words change
  only through the sites below.

**Checker** (`scripts/charge_closure.py`). Additions for the Vec owner, all
through the scanner inventory of `scripts/caller_bindings.py`:

- struct literals of `Vec` (constructor `Self` in a `Vec` context) in the vec
  module only; the vec module's `IntoIter` is not the Box slice `IntoIter`;
- assignments in the vec module to a field `ptr`, `cap` or `policy` (any
  receiver), to `*self`, and through the `&mut` parameters `*ptr`, `*cap`
  (`grow_for_push`);
- every `mem::swap`, `replace` or `take` call in the vec module; a borrow of a
  storage word is accepted only as an argument of such a call on the same
  line, a pattern binding never;
- the construction of `Allocation` in the vec module;
- every library call of `Vec::from_raw_parts` (any path except `alloc::`/`std::`)
  in every file;
- extractions: `ptr::read(&<path>.<field>)` of a charge field in the vec
  module, and every method call `.into_raw_parts()` in every non-proof file
  (the Box form is an associated function, matched separately);
- macros naming `Vec::from_raw_parts` or `.into_raw_parts()`, or, in the vec
  module, `from_raw_parts`, `into_raw_parts` or `ptr::read` (none today).

The second proof file is pinned like the first (sha256 of each item, no
`kani::assume`, `any_where` or stub, the harness set equal to the listed one);
the 15 Vec functions holding a harness-mapped site or a `CHARGE_ROWS` row are
body-pinned. `charge_closure.qualify` gives a harness its module path;
`premise_status.charge_basis` and the Kani controls use it.

**Closure** (`python3 scripts/charge_closure.py`): 117 charge sites (89
before this step): 42 harness, 60 `open`, 15 `excluded`. The Box owners are
unchanged (89 sites: 22, 54, 13); the reason of the `open` Box site in
`Vec::try_into_boxed_slice` now names the Vec step.

| Owner | Sites | Harness | Open | Excluded | Statically closed |
| --- | ---: | ---: | ---: | ---: | --- |
| `Vec` | 27 | 20 | 5 | 2 | no |
| `Allocation` (in `Vec::drop`) | 1 | 0 | 1 | 0 | no (built from an existing `Vec`, whose owner is not closed; run by `vec_new_in_local`, `vec_reserve_and_shrink_local`, `vec_try_push_local`) |
| `Box`, `Buffer`, `IntoIter`, `AllocationGuard`, `CallRelease` | 89 | 22 | 54 | 13 | as before (only `Buffer`) |

The 27 `Vec` sites:

| Site | Disposition |
| --- | --- |
| literals in `new`, `empty`, `try_from_std_in` | harness |
| writes of `ptr`, `cap` in `resize_storage` (2), `try_push` (2) and of `*ptr`, `*cap` in `grow_for_push` (2) | harness |
| `mem::swap` in `try_reuse_larger_buffer` (3: `ptr`, `len`, `cap`), `Vec::try_clone_from`, `IntoIter::try_clone_from` | harness |
| `ptr::read(&owner.policy)` in `into_raw_parts`; `.into_raw_parts()` in `leak`, `try_into_flattened`, `into_std`, `try_into_boxed_slice` | harness |
| `Vec::from_raw_parts` in `try_into_flattened` | harness |
| the literal in the public `unsafe fn from_raw_parts` | `excluded` (public `unsafe` entry point) |
| `Vec::from_raw_parts` in the public `unsafe fn String::from_raw_parts` | `excluded` (inside a public `unsafe` entry point) |
| the literal in `from_boxed_slice` | `open`: built from an existing `Box`, whose owner is not closed |
| `.into_raw_parts()` in `String::into_raw_parts` | `open`: the String owner is not in this step |
| `.into_raw_parts()` in `VecDeque::from_vec`; `Vec::from_raw_parts` in `VecDeque::into_vec` and `VecDeque::try_from_std_in` | `open`: VecDeque conversions, not in this step |

The `Vec` owner is therefore not closed, for three independent reasons: the
public `unsafe` constructor `Vec::from_raw_parts` is a writer whose words are
the caller's (`excluded`, as `Box::from_raw_parts` keeps `Box` open), the
conversion from a `Box` inherits the open `Box` owner, and the String and
VecDeque sites are outside this step. Under the rule, `excluded` leaves an
owner not closed, so even with every `open` site harnessed `Vec` would stay
open while `from_raw_parts` exists (decision 1 below).

**Rows.** The Vec rows of the four credit contracts, from the certificate's
`obligations` (counted as below), and `CHARGE_ROWS`:

| Function | Rows | Kind | Disposition | Why |
| --- | --- | --- | --- | --- |
| `try_from_std_in` (`src/vec/ownership.rs`) | `allocation_credit` 3, `transferred_credit` 1 | create | moved to `pinned-ownership-induction` | charges and sets the owner in the same function; its harnesses (local and owned) verified; local-ledger instantiations only |
| `resize_storage` | `allocation_credit` 1, `reallocation_credit` 1 | consume `Vec` | stays `premise-stated-not-proved` | uses the charge of an existing `Vec`; `Vec` not closed |
| `grow_for_push` | `allocation_credit` 1, `reallocation_credit` 1 | consume `Vec` | stays | as above |
| `Vec::drop` | `released_credit` 1, `transferred_credit` 1 | consume `Vec` | stays | as above |
| `into_std` | `released_credit` 1, `transferred_credit` 1 | consume `Vec` | stays | as above |
| `into_raw_parts` | `transferred_credit` 1 | consume `Vec` | stays | as above |
| `try_into_flattened` | `transferred_credit` 1 | consume `Vec` | stays | as above |
| `try_into_boxed_slice` | `transferred_credit` 1 | consume `Vec` (Vec to Box) | stays | as above |
| `from_raw_parts` | `transferred_credit` 1 | public `unsafe` entry point | stays | not covered by the basis (`excluded`) |

Box and Vec conversions. Vec to Box (`try_into_boxed_slice`): the function is
run by `vec_try_into_boxed_slice_local` (the Vec's shrink, the extraction and
the Box construction, with the Box's layout and policy checked and the Box
dropped), but its row consumes an existing `Vec`, which is not closed, so it
stays stated; the Box site there stays `open` for the same reason. Box to Vec
(`from_boxed_slice`): it has no credit row; its `Vec` literal and its
`Box::into_raw_parts` extraction stay `open` because `Box` is not closed, and
no harness runs it. Neither conversion becomes provable in this step. String
(`try_into_boxed_str`, `into_raw_parts`, `from_raw_parts`) and VecDeque rows
are not touched.

**Controls.**

| # | Control | Mechanism | Result |
| --- | --- | --- | --- |
| 1 | new unharnessed writer of a Vec charge field (`self.cap = self.cap;` in `try_shrink_to_fit`) | `charge_closure.controls` (`vec-new-charge-field-writer`) | refused: charge site without an entry |
| 1b | a `&mut` borrow of a storage word outside an exchange (`let _words = &mut self.cap;`) | `vec-storage-word-borrowed` | refused: borrow of a charge field |
| 3 | construction without a committed charge of the same bytes (`try_from_std_in` reserves against `Accounting::Unmetered`) | Kani, `verify_budget_native.py --mutations` (`vec-construct-other-accounting`, harness `vec_try_from_std_in_local`) | see the check table |
| 4 | release of a different byte count (`Vec::drop` builds `Allocation` with `Layout::new::<u8>()`) | Kani (`vec-release-other-bytes`, `vec_new_in_local`) | see the check table |
| 4b | reallocation from a different byte count (`resize_storage` passes `Layout::new::<u8>()` as the old layout) | Kani (`vec-reallocate-other-bytes`, `vec_reserve_and_shrink_local`) | see the check table |
| 5 | policy changed between allocation and release (`Vec::drop` releases to `Accounting::Unmetered`) | Kani (`vec-release-other-policy`, `vec_new_in_local`) | see the check table |
| 6 | harness with a `kani::assume` in the Vec proof file | `charge_closure.controls` (`vec-harness-assumes`) | refused: a charge harness restricts its inputs |

A Kani control is detected when its harness fails with an assertion
`committed(ledger) == ..` located in the Vec proof file. The Box controls of
step 3 are unchanged and run in the same check.

Unit tests (`scripts/test_verify.py`, `LedgerBasisTests`): the std adoption
row gets the basis and loses it without its owned harness; the `Vec`
consume rows (`resize_storage`, `drop`, `into_std`, `into_raw_parts`,
`try_into_boxed_slice`) stay stated; `Vec` and `Allocation` are not closed;
the scanner and Kani control lists include the Vec controls.

**Product files.** `src/vec.rs`: a `#[cfg(kani)]` module declaration
(`charge_proofs`), appended after the existing proof modules. No other product
file changed.

**Certificate counts.** From the certificate's own `obligations` and
`obligation_counts` (local `target/verification/i16/unit2/vec/counts/`, the
method of "Owner-credit refinement": the marker `charge-closure:checked` after
`charge_closure.report` and `ledger-refinement:checked` after
`ledger_refinement.check` pass on this tree). Before: this branch at
`ec32eae` with the summaries of the `call_with` step. After: this tree with
fresh `budget-native` (with mutations: 44 harnesses, 16 of them Vec, 10
controls), fresh `owner-protocol` (with mutations) and fresh all-target
`direct-verus` summaries; the `string`, `shared`, `btree`, `btree-set`,
`hash-map`, `hash-set`, `binary-heap`, `vec-deque` and `scratch-slice`
summaries reused from earlier runs, with the VecDeque and HashMap harness
names taken as verified (their Kani runs were not repeated in this session),
as in the earlier count runs.

| Disposition | Before (`ec32eae`) | After |
| --- | ---: | ---: |
| solver-and-source-connected | 125 | 125 |
| instantiated-kani | 38 | 38 |
| instantiated-kani@method | 4 | 4 |
| instantiated-kani+local | 39 | 39 |
| instantiated-kani+trust | 14 | 14 |
| trust-boundary | 1 | 1 |
| pinned-drop-model | 8 | 8 |
| relaxed-projection | 6 | 6 |
| pinned-ownership-induction | 38 | 42 |
| premise-stated-not-proved | 923 | 919 |
| unproved | 0 | 0 |
| total | 1,196 | 1,196 |

The four moved rows are the `try_from_std_in` rows of `src/vec/ownership.rs`
(compared row by row; every Box row keeps its disposition). Row bases:
`allocation_credit` 27, `reallocation_credit` 3, `transferred_credit` 12 under
`pinned-ownership-induction`. Without the charge-check marker the count is 0
and 961, as before. VecDeque (`src/deque.rs`) has no row of the four credit
contracts in the certificate (its storage sites are bound to the `deque_*`
caller contracts of its own area). The full certificate campaign
(`scripts/verify_panic_paths.py`) was not run; no certificate was assembled.

**Machine code.** Product file touched: `src/vec.rs` (the `#[cfg(kani)]`
module declaration). The five benchmark executables against `72c1872`:
byte-identical by `cmp`; `codegen_diff.py` 691, 834, 706, 645 and 573 bodies
with 0 differing. `Tracked::assume_new` occurrences in `src`: unchanged.

**First failures** (fixed without weakening, rerun):

- `vec_try_clone_from_local` with both length pairs, then the (1, 2) pair
  alone, ran CBMC out of memory; it was split into the three harnesses above.
- The first equal-length run failed an assertion of the harness itself: the
  base passed to `charged` counted the target's own charge twice; the base is
  now the start plus the source's charge. No product change.
- `vec_into_iter_try_clone_from_local` ran out of memory with lengths (1, 2)
  and (0, 1) (the latter also with `kissat`); only (1, 0) is kept (above).
- A cover property of `vec_try_push_local` was not satisfiable for
  `LengthLimit(1)` (three pushes); the cover now names the reachable length
  `min(max_len, 3)`.
- The first form of control 4b (`Layout::new::<u8>()` as the old layout) was
  not detected: `storage::reallocate` refuses a layout of another alignment
  before touching the ledger, so the harness held. It now passes
  `Layout::new::<T>()` (same alignment, one element), which the harness
  detects (`committed(ledger) == base + ..`).

**Checks** (2026-12-01, one at a time). The proof file was reformatted by
rustfmt after a first round of checks (signature line breaks and trailing
commas; the pins were updated); every check below was run again on the final
tree, and the table gives those runs.

| Check | Result | Time |
| --- | --- | ---: |
| byte identity (five executables vs `72c1872`) | byte-identical, 0 differing bodies (also before the reformatting) | 45 s |
| `python3 scripts/verify_budget_native.py --mutations` | PASS, 44 harnesses (14 Box and 16 Vec charge harnesses; Vec verification times 0.9 s to 280 s, 818 s in all), every cover satisfied, 10 controls detected (the 4 Vec controls among them) | 26 min 3 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0; `source_closure_complete` true, 180 unsafe callers; 64 of 64 mutations detected | 27 min 40 s |
| `python3 scripts/verify_direct_verus.py` (all 35 targets, `--no-cheating`) | PASS; `local-budget` 349, `concurrent-budget` 335, `ledger-refinement` 366 | 6 min 56 s |
| `python3 scripts/charge_closure.py --controls` | pass; 7 scanner controls refused | 11 s |
| `policy_spec.py`, `ledger_cell_spec.py`, `ledger_atomic_spec.py` | exit 0 | under 1 s each |
| `python3 scripts/verus_std_specs.py --controls` | 13 controls refused | under 1 s |
| `python3 tools/verifast/check.py --offline` | ALL PASSED | 36 s |
| `python3 scripts/check_unsafe_inventory.py` | exit 0; 607 blocks, 117 + 2 signatures, 42 impls routed | 3 s |
| certificate counts (above) | 42 / 919; the same Vec rows as on the pre-format tree | 9 s |
| `cargo test --locked --offline` (default; `--all-features`) | 451 passed, 0 failed; 463 passed, 0 failed | 70 s; 20 s |
| `bash scripts/verify.sh` (quick: runner with `test_verify.py`, format, tests, clippy) | PASS (`test_verify.py` 96 tests OK) | 3 min 41 s |
| `bash scripts/verify.sh --check docs` | PASS (run after the last edit of this section) | under 10 s |

Not run in this step: the full certificate campaign
(`scripts/verify_panic_paths.py`), `scripts/check_link_exits.py`,
`verify_shared.py`, loom and `verify_wrapping_memory.py` (no file they read
changed except through the `#[cfg(kani)]` module).

**What it establishes, and its limits.** For the four `try_from_std_in` rows:
the premise of `allocation_credit` and `transferred_credit` at the std
adoption holds for the listed instantiations (local ledgers only: an
arbitrary `Budget::Limited` ledger and `OwnedBudget`), from the ledger sum
(direct targets), the refinement of the contracts over the local ledger, the
Kani harnesses of the function (constructor: committed bytes grow by exactly
the capacity layout, the policy names that ledger; refusal: unchanged), the
pinned writer set of the Vec charge fields and policy determinism. It is not
a solver proof for every `T` or policy value. The other twelve Vec rows have
harnesses on their functions but stay stated, because their premise is the
charge invariant of an existing `Vec`, which needs the `Vec` owner closed.

**Decisions for the owner.**

1. `Vec` cannot close while the public `unsafe fn Vec::from_raw_parts` (and
   its call inside the public `unsafe fn String::from_raw_parts`) is an
   `excluded` writer, whatever else is harnessed; the same holds for `Box`
   and `Box::from_raw_parts`. Closing either needs a rule for these sites
   (for example: the words a public `unsafe` constructor receives are the
   trust item "the caller of a public `unsafe fn` meets its documented
   contract", applied at site level in the owner closure, not only at row
   level), or the owner stays open and its consume rows stay stated. This is
   decision 2 of step 3, now affecting both owners. (Resolved by the owner
   rule restated on 2026-12-01; see "Trust sites of the public unsafe
   constructors" below.)
2. Cross-owner sites (`from_boxed_slice`, `try_into_boxed_slice`, the String
   and VecDeque conversions) inherit the other owner's closure. A joint
   closure of `Box` and `Vec` would need harnesses on the 49 `open` Box sites
   (the consuming Box functions) besides decision 1.
3. The concurrent policies and the `IntoIter::try_clone_from` charge of a
   non-empty replacement remain uncovered (memory of the machine).

**Next owner (VecDeque), rough estimate.** `VecDeque` (`src/deque.rs`) has the
same shape as `Vec` (`ptr`, `cap`, `policy`, plus `head`; a Drop-local
`Allocation`; growth, shrink and contiguous rearrangement; `from_vec`,
`into_vec`, `try_from_std_in`; whole-value exchanges in `try_clone_from`).
About a dozen writer sites and a similar number of harnesses, at a similar
cost per harness (the rearranging reallocations are likely to need the same
splitting as `try_clone_from`). It would turn the three VecDeque `open` Vec
sites into harnessed ones, but no row would move: the certificate binds no
row of the four credit contracts in `src/deque.rs` (its storage sites use the
`deque_*` caller contracts), and `Vec` would stay open for decision 1.

### Trust sites of the public unsafe constructors (owner rule restated 2026-12-01)

The owner restated the rule already approved on 2026-11-26 (item 3) and on
2026-12-01 for `CallRelease::new`. If a public `unsafe fn` states a
requirement in its `# Safety` section, meeting it is the caller's
obligation. If the requirement is one the library made up, it does not go
into the manual; the library proves it instead. Decision 1 of step 4 is
therefore not a new decision, and `scripts/charge_closure.py` now applies
the rule at site level.

**New disposition `trust`.** A charge site whose words are the arguments of
a public `unsafe fn` is a `trust` site (fixed item `public-unsafe-caller`).
It holds only while the checker finds two things in the source:

- the function is declared `pub unsafe fn`;
- its `# Safety` section states the pinned charge clause (`TRUST_DOCS`).

A `trust` site does not block closure. `excluded` and `open` sites still
block it.

| Site | Function's `# Safety` clause (checked) | Disposition |
|---|---|---|
| `Box` literal in `Box::from_raw_parts` | "`policy` must own the existing charge for the full allocation" | `trust` |
| `Box::from_raw` calling `from_raw_parts` | "without a budget charge" (policy `Unmetered`) | `trust` |
| `Vec` literal in `Vec::from_raw_parts` | "The budget of `policy` must already hold a charge of exactly `capacity * size_of::<T>()` bytes" | `trust` |
| `Vec::from_raw_parts` in `String::from_raw_parts` | "All Vec::from_raw_parts allocation, initialized-prefix, limit and budget requirements apply" | `trust` |

**Sites moved from `excluded` to `open`.** The functions below are public
`unsafe` (or private `unsafe`), but their `# Safety` sections cover only
value validity: an initialized `T`, UTF-8, or the checked C-string or
OS-string encoding. The charge they carry comes from an input `Box` through
library code. It is the library's own requirement, so it has to be proved,
and the sites are `open` until the `Box` owner closes.

| Site | Disposition |
|---|---|
| `Box::assume_init` (owned and slice), the `from_raw_parts` calls | `open` |
| `Box<str>::from_utf8_unchecked`, the `from_raw_parts` call | `open` |
| private `from_bytes_unchecked` (CStr, OsStr), the 2 `into_raw_parts` and 2 `from_raw_parts` sites | `open` |

The macro bodies (`box_unsize`, `pin_box_unsize`, the two downcast macros)
stay `excluded`, and `excluded` blocks closure. They are library code that
expands at the user's site, not a caller promise.

**Row label.** A consume row whose owner closes only through `trust` sites
is reported as `pinned-ownership-induction+trust`
(`premise_status.OWNERSHIP_TRUST`). This keeps it apart from rows that rest
on proofs alone, the same way `instantiated-kani+trust` is kept apart. A
create row does not depend on the owner, so its label does not change.

**Effect now: none.** No owner closes through the change:

- `Vec` still has 5 `open` sites: `from_boxed_slice`, `String::into_raw_parts`
  and three VecDeque conversions.
- `Box` has 56 `open` sites (49 before, plus the 7 above).

No row changes disposition, so the counts stay 42 `pinned-ownership-induction`
and 919 `premise-stated-not-proved`.

The `Vec` wording was "correct existing budget charge". On the owner's
instruction of 2026-12-01 the `# Safety` section of `Vec::from_raw_parts` now
states the charge exactly:

- `capacity * size_of::<T>()` bytes, the size of `Layout::array::<T>(capacity)`
  (zero for a zero-sized `T` or a zero capacity);
- held by the budget of `policy`, as `into_raw_parts` leaves it;
- not dropped, deallocated or released by any other owner, and released
  exactly once by the returned `Vec`.

The checker pins this clause. The change is to a doc comment only: the five
benchmark executables are byte-identical to `72c1872` (0 differing bodies),
and the certificate counts are unchanged.

**Checks.**

- `charge_closure.py --controls`: 9 controls refused, the 7 before plus 2 new
  ones. The new ones reword the charge clause of the `Vec::from_raw_parts`
  `# Safety` section, and make `Box::from_raw_parts` `pub(crate)`; both are
  refused.
- `test_verify.LedgerBasisTests`: 14 tests OK. They include a what-if run in
  which the open `Vec` sites are taken as harnessed. In that run `Vec` closes,
  the `Vec::drop` row is `pinned-ownership-induction+trust`, and `Vec` no
  longer closes once its trust sites are withdrawn.

### Step 5: the Box consuming functions (2026-12-01)

Step ① of the owner-approved plan: harness every `open` Box charge site of
`scripts/charge_closure.py` so that the `Box` owner can close under
`pinned-ownership-induction`. The harness method of steps 3 and 4 is applied
unchanged: the same conditions (a), (b) and (c), the same checker, the same
Kani runner and the same completion rule. No disposition was added. The
closure was changed from per owner to one joint group (below), on the owner's
course correction of 2026-12-01.

**Result.** 55 of the 56 `open` Box sites now map to harnesses that verified.
The Box, Vec, IntoIter, AllocationGuard, CallRelease and Allocation owners now
close together as one group. The group is still not closed. 3 sites stay
`open`: one extraction into `Strong` and two creations of a `Vec` in VecDeque
code. The 4 macro bodies stay `excluded`: the owner rule of 2026-12-01 keeps
them `excluded`, and `excluded` blocks closure. No certificate row moved.
(The follow-ups approved by the owner on 2026-12-01, at the end of this
section, change this: the macro bodies are harnessed, the chars collector has
non-empty cases, and the group's blocking list is down to the 3 `open` sites.)

**Joint closure group (course correction of 2026-12-01).** Until this step
each owner closed on its own, and a site whose input came from another owner
stayed `open` until that owner closed. Box and Vec hand charges to each other:
`Vec::from_boxed_slice` takes a Box's charge, and `Vec::try_into_boxed_slice`
takes a Vec's charge. The guards, `IntoIter` and `CallRelease` are built from
a Box. Each owner therefore waited on another, and none of them could ever
close, however many harnesses verified. This was a defect of the rule, not a
missing proof, and it is now fixed:

- `GROUP` = `Box`, `IntoIter`, `AllocationGuard`, `CallRelease`, `Vec`,
  `Allocation`. These owners close as one induction. The group is closed when
  every site of every member is `harness` (with every harness verified) or
  `trust`. `closed(owner)` for a member means that the group is closed.
  `trusted(owner)` for a member lists the trust sites of the whole group, so
  a group consume row is `pinned-ownership-induction+trust`.
- A site whose input comes from another group member is `harness` once its
  harnesses verify. Examples: `vec_from_boxed_slice_local`,
  `vec_try_into_boxed_slice_local`, `box_into_inner_local`,
  `box_slice_into_iter_local`, `box_call_with_local`, and the drop harnesses.
- `Buffer` is kept outside the group, and the group depends on it
  (`GROUP_DEPENDS`). This differs from the instruction, which listed `Buffer`
  as a member; it is a decision for the owner (below). No `Buffer` site takes a
  charge from a group owner, so its own closure is a self-contained induction.
  As a member it would have taken its three proved rows (`Buffer::reserve`,
  `finish`, `drop`) back to stated, although no proof is missing. The group
  needs `Buffer` closed, because the `Box::from_raw_parts` site in
  `Buffer::finish` takes the Buffer's charge.
- Sites outside the group are classified by direction:
  - A site that only *extracts* a group owner's charge into an external owner
    needs its extraction step harnessed. It blocks the group only if it leaves
    a group owner armed.
  - A site that *creates* a group owner from an external owner's charge stays
    `open` until that external owner is proved.

**Harnesses.** 22 new actual-Rust Kani harnesses in `src/boxed/charge_proofs.rs`
(18 without features, 4 under `#[cfg(feature = "std")]`) and 1 in
`src/vec/charge_proofs.rs`. They run the real product functions with the real
ledger: no stub, no `kani::assume`, Kani's unwinding assertions on
(`#[kani::unwind(5)]`), and every cover property satisfied. The ledger is
`local()`: `MemoryBudget::new(kani::any())` with an arbitrary prior retained
charge, as in steps 3 and 4. Each harness builds its input `Box` with a
harnessed constructor (`try_new_in`, `try_copy_from_slice_in`,
`try_new_uninit_in`, `try_from_str_in` and similar). After each step it calls
the helper `charged(owner, ledger, base)`, which checks that the committed
bytes equal `base` plus `Box::allocation_layout(owner).size()` and that the
owner's policy names the ledger (`Accounting::same_domain`). It drops
everything it built and checks that the committed bytes are back at their
start.

| Harness | Product functions | Instantiations |
| --- | --- | --- |
| `box_into_inner_local` | `into_inner` (its `AllocationGuard`), `into_raw_parts` | `T = ()`, `u64`; `Budget::Limited` |
| `box_into_boxed_slice_and_array_local` | `into_boxed_slice`, `try_into_array` (refused `N = 2`, accepted `N = 1`) | `T = ()`, `u64` |
| `box_take_and_write_local` | `take`, `write` | `T = ()`, `u64` |
| `box_assume_init_local` | `assume_init` (sized and slice), after every value is written | `T = ()`, `u64`; `[()]` length 3, `[u64]` lengths 0 and 3 |
| `box_leak_local` | `leak` (the charge stays, as documented), then `from_raw_parts` with the same ledger | `T = ()`, `u64` |
| `box_unmetered_raw_and_std` | `into_raw`, `from_raw`, `into_std`, `from_std`, `into_std_vec`, `into_std_string` | `T = ()`, `u64`, one-element slice, `"ab"`; `Unmetered` (the owner names no ledger) |
| `box_slice_into_iter_local` | `into_iter` (`IntoIter` construction), one `next`, the `IntoIter` `Drop` | `[()]` length 3, `[u64]` lengths 0, 1, 3 |
| `box_str_local` | `Box<str>::empty_in`, `try_from_str_in`, `into_bytes`, `try_from_utf8` (valid and two arbitrary bytes, accepted and refused), `from_utf8_unchecked` | `"ab"`, `[u8; 2]` arbitrary |
| `box_str_from_std_string_local` | `try_from_std_string_in` (adoption and shrink, refusal) | `String` `"ab"` with capacity 2 and 3 |
| `box_str_from_chars_local` | `try_from_fallible_chars_in` | the empty char source only |
| `box_str_from_texts_local` | `try_from_fallible_texts_in` | one chunk `"ab"` |
| `box_c_str_local` | `Box<CStr>::try_from_c_str_in`, `try_into_bytes_with_nul`, `try_from_bytes_with_nul` (valid and three arbitrary bytes), `from_bytes_unchecked` | `"ab\0"`, `[u8; 3]` arbitrary |
| `box_try_clone_from_local` | `Box<T>::try_clone_from` (`*self = replacement`) | a harness-local 264-byte `Big` value with a `TryClone` impl and no copy witness (the replacement path needs more than 256 bytes) |
| `box_slice_try_clone_from_local` | `Box<[T]>::try_clone_from` (replacement) | `[u64]` lengths (1, 2) |
| `box_str_try_clone_from_local` | `Box<str>::try_clone_from` (replacement) | `"a"` from `"bc"` |
| `box_c_str_try_clone_from_local` | `Box<CStr>::try_clone_from` | `"a\0"` from `"bc\0"` |
| `box_call_with_local` | `call_with` (`CallRelease`): the charge holds during the call and is released after it; the call drops the std owner, or returns it (accounting ends) | `T = ()`, `u64` |
| `box_os_str_local` (std) | `Box<OsStr>::try_from_os_str_in`, `from_bytes_unchecked`, `Box<Path>::try_from_os_str`, `try_into_os_str` | `"ab"` |
| `box_os_string_and_path_buf_local` (std) | `try_from_std_os_string_in`, `try_from_std_path_buf_in` | `"ab"` |
| `box_os_str_try_clone_from_local` (std) | `Box<OsStr>::try_clone_from` | `"a"` from `"bc"` |
| `box_path_try_clone_from_local` (std) | `Box<Path>::try_clone_from` | `"a"` from `"bc"` |
| `box_string_conversions_local` | `String::into_raw_parts` (the inner `Vec::into_raw_parts`), `String::from_raw_parts` with the same parts, `String::try_into_boxed_str` (`Vec::try_into_boxed_slice`, `Box::from_utf8_unchecked`) | `"ab"` pushed into `String::new_in` |
| `vec_from_boxed_slice_local` (Vec file) | `Vec::from_boxed_slice`: the Box's bytes and ledger move to the Vec, and the Vec's `Drop` releases them | `[()]` length 3, `[u64]` lengths 0 and 3 |

All policies are `Budget::Limited` over the local ledger, except where the
table says otherwise. The std harnesses run in a second Kani invocation with
`--features std` (`scripts/verify_budget_native.py`, log `native-std.log`).
`charge_closure.STD_HARNESSES` lists them. The checker refuses any difference
between that list and the `#[cfg(feature = "std")]` harnesses of the proof file.

**Bounded or not covered** (listed, not claimed):

- `try_from_fallible_chars_in` ran CBMC out of memory (the machine's 15 GB,
  in the propositional reduction) with the source `['a', 'é']`, with `['é']`,
  with `['a']`, with `['a']` and the `cadical` solver, and with `['a']` at
  `#[kani::unwind(3)]`. Only the empty source is kept. That case charges zero
  bytes, so the harness checks the conversion of an empty `Box<[u8]>`. It does
  not check a non-zero charge through this function.
- `try_from_fallible_texts_in` ran out of memory with the chunks `["a", "bc"]`.
  The single chunk `"ab"` is kept (344 s).
- The C-string literal `c"ab"` is not supported by Kani ("unsupported
  construct"). The harnesses build the `CStr` with `CStr::from_bytes_with_nul`.
- As in steps 3 and 4: `ConcurrentBudget`, `OwnedConcurrentBudget` and `&P`
  policies; unsized `T` other than slices, `str`, `CStr`, `OsStr` and `Path`
  (no `dyn` owner: the unsizing macros are `excluded`).
- `Strong::try_from_box_with`: a harness on `Rc::<T>::try_from_box_with`
  (`T = ()`, `u64`, policy `Unmetered`) reached only the refusal path. Its
  success cover was unreachable under Kani, so the release of the Box's charge
  in that function is not proved. The harness was removed, and the site stays
  `open`.
- `Pinned` (`into_pin`, `as_ref`, `as_mut`, `into_std`, `from_std`) has rows
  but no charge sites and no harness. Its rows are not in `CHARGE_ROWS`.

**Closure** (`python3 scripts/charge_closure.py`; 117 sites before and after):

| Owner | Sites | Harness before | Harness after | Open before | Open after | Excluded | Trust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Box` | 75 | 13 | 68 | 56 | 1 | 4 | 2 |
| `Buffer` (outside the group; closed) | 6 | 6 | 6 | 0 | 0 | 0 | 0 |
| `IntoIter` | 1 | 0 | 1 | 1 | 0 | 0 | 0 |
| `AllocationGuard` | 6 | 3 | 6 | 3 | 0 | 0 | 0 |
| `CallRelease` | 1 | 0 | 1 | 1 | 0 | 0 | 0 |
| `Vec` | 27 | 20 | 23 | 5 | 2 | 0 | 2 |
| `Allocation` | 1 | 0 | 1 | 1 | 0 | 0 | 0 |
| all | 117 | 42 | 106 | 67 | 3 | 4 | 4 |

The 55 Box sites now mapped to harnesses:

- the `from_raw_parts` calls in `into_boxed_slice`, `take`, `write`,
  `try_into_array`, `into_bytes`, `try_into_bytes_with_nul`,
  `try_into_os_str`, `Box<Path>::try_from_os_str`,
  `try_from_std_path_buf_in`, both `assume_init`, `from_utf8_unchecked`, both
  `from_bytes_unchecked` and `Vec::try_into_boxed_slice` (15);
- the six `*self = replacement` writes of `try_clone_from`;
- the 19 `into_raw_parts` extractions in the Box functions,
  `Vec::from_boxed_slice` and `call_with`, and the 2 in
  `from_bytes_unchecked`;
- the `ptr::read(&this.policy)` in `into_raw_parts`;
- the 12 library calls of `from_utf8_unchecked`, `from_bytes_unchecked` and
  `from_raw` (in `from_std`), including `String::try_into_boxed_str`.

The value-validity `unsafe fn`s (`assume_init`, `from_utf8_unchecked`, the
private `from_bytes_unchecked`) are proved, not trusted: their `# Safety`
sections do not state the charge.

Also mapped to harnesses now: the `IntoIter` literal, the three
`AllocationGuard` sites built from a Box or an `IntoIter`, the `CallRelease`
literal, the `Allocation` guard of `Vec::drop`, and the `Vec` literal in
`from_boxed_slice` (group-internal). On the Vec side, the `.into_raw_parts()`
call of `String::into_raw_parts` is mapped too. `String` is literally one
`Vec<u8, P, L>` word (`src/string.rs`: `String { bytes: Vec<u8, P, L> }`), so
its charge is the charge of a group Vec, and `box_string_conversions_local`
covers it.

Sites outside the group, by direction:

| Site | Direction | Disposition | Reason |
| --- | --- | --- | --- |
| `Box::into_raw_parts` in `Strong::try_from_box_with` | extraction out of the group | `open` | `into_raw_parts` disarms the Box, but library code in the same function then releases the Box's charge (`storage::deallocate` with the Box's layout and policy). That release is not proved: a harness reached only the refusal path (above). |
| `.into_raw_parts()` in `VecDeque::from_vec` | extraction out of the group | `harness` (the `Vec::into_raw_parts` harnesses `vec_raw_parts_local`; the body of `from_vec` is pinned) | `Vec::into_raw_parts` disarms the Vec (`ManuallyDrop`), and the words go only to the external `VecDeque` literal. No group owner stays armed. |
| `.into_raw_parts()` in `String::into_raw_parts` | inside the group (String is one Vec) | `harness` | `box_string_conversions_local` |
| `Box::from_utf8_unchecked` in `String::try_into_boxed_str` | inside the group | `harness` | `box_string_conversions_local` |
| `Vec::from_raw_parts` in `VecDeque::into_vec` | creates a group Vec from an external owner's charge | `open` | the VecDeque owner is not proved |
| `Vec::from_raw_parts` in `VecDeque::try_from_std_in` | creates a group Vec in VecDeque code | `open` | The charge is admitted in this function from a std deque. It goes into a group Vec, and then into the external VecDeque. It is not harnessed, because VecDeque is not in this step. |

The group is not closed. It has 7 blocking sites:

1. The 4 `excluded` macro bodies (`box_unsize`, `pin_box_unsize`, `downcast`,
   `error_downcast`). The rule of 2026-12-01 keeps them `excluded`, and
   `excluded` blocks closure. `downcast` and `error_downcast` are internal
   (`macro_rules!` without `#[macro_export]`, expanded only inside the
   library). `box_unsize` and `pin_box_unsize` are exported, and the library
   also expands them (`into_slice`, the error-message constructors).
2. The 3 `open` sites in the table above: the `Strong` release and the two
   VecDeque creations.

**Rows.** `CHARGE_ROWS` gains 35 `consume` entries for the Box functions:
`Box::drop`, `AllocationGuard::drop`, `CallRelease::drop`, `call_with`,
`into_raw_parts`, `into_inner`, `into_boxed_slice`, `take`, `write`, both
`assume_init`, `into_std`, `from_std`, `try_into_array`, `into_std_vec`, the
`IntoIter` `Drop`, the nine `Box<str>` functions, the two text collectors, and
the nine `CStr`/`OsStr`/`Path` functions. Each lists its harnesses. It names
the owner whose closure it needs: `Box`, or `AllocationGuard`, `IntoIter` or
`CallRelease` for their `Drop` bodies. All of these are group members, so
every entry needs the group closed. Every new entry is `consume`, because each
function uses the charge of a `Box` that existed before the call. The group is
not closed, so no row moves. The Vec consume rows of step 4 also stay. `Buffer`
stays closed, and its 3 rows keep the basis. The counts are unchanged:

| Disposition | Before (`8b0232d`) | After |
| --- | ---: | ---: |
| pinned-ownership-induction | 42 | 42 |
| pinned-ownership-induction+trust | 0 | 0 |
| premise-stated-not-proved | 919 | 919 |
| total | 1,196 | 1,196 |

(Every other disposition is unchanged: solver-and-source-connected 125,
instantiated-kani 38, `@method` 4, `+local` 39, `+trust` 14, trust-boundary 1,
pinned-drop-model 8, relaxed-projection 6, unproved 0.) The counts come from
the certificate's own `obligations` and `obligation_counts`, by the method of
step 4 (local `target/verification/i16/unit2/box/counts/count.py`). The
`budget-native` and `direct-verus` summaries come from fresh runs of this
step. `owner-protocol` was also run fresh in this step, as one of the checks
below. The `string`, `shared`, `btree`, `btree-set`, `hash-map`, `hash-set`,
`binary-heap`, `vec-deque` and `scratch-slice` summaries are reused from
earlier runs. The VecDeque and HashMap harness names are taken as verified, as
in the earlier count runs. Each Box row has the same disposition before and
after (compared row by row).

If the group closed with its 4 trust sites (`Box::from_raw_parts`, `from_raw`,
`Vec::from_raw_parts`, `String::from_raw_parts`), every consume row of a group
owner would be `pinned-ownership-induction+trust`. The unit test's what-if run
checks this. It maps the 3 `open` and the 4 `excluded` group sites to
harnesses. The `into_inner` and `Vec::drop` rows are then
`pinned-ownership-induction+trust`. Each row is stated again in three cases:
without `vec_from_boxed_slice_local` (one intra-group harness), without its
own harness, or with the `VecDeque::into_vec` creation site `open` again.

**Checker changes** (`scripts/charge_closure.py`):

- Body pins allow several functions of one file under one key (the `Box<CStr>`,
  `Box<OsStr>` and `Box<Path>` impls share `(foreign.rs, Box, try_clone_from)`,
  `from_bytes_unchecked` and `try_from_os_str`). The key then pins the sorted
  list of all their bodies. A missing body is still refused.
- Proof-file items with a repeated name get the suffix `@2`, `@3`, .. in file
  order. The harness-local `Big::try_clone` would otherwise shadow the pinned
  helper `try_clone`, and that helper would not be pinned.
- `STD_HARNESSES`, and a check that the `std`-gated harnesses are exactly that
  list.
- `GROUP`, `GROUP_DEPENDS`, `closed`/`trusted` over the group, the helper
  `out(reason, ..)` for an extraction out of the group (a `harness` entry with
  its reason), a `group` entry in the summary (its blocking sites), and
  `closure_controls()`.

**Controls.**

| # | Control | Mechanism | Result |
| --- | --- | --- | --- |
| 1 | a body of one of several functions sharing a key changed (`Box<Path>::try_clone_from` adds `.map_err(\|e\| e)`) | `charge_closure.controls` (`shared-key-body-changed`) | refused: pinned function body changed |
| 2 | a std harness without its `#[cfg(feature = "std")]` | `charge_closure.controls` (`std-harness-ungated`) | refused: std-gated harness set changed |
| G1 | the group with every open and excluded site taken as harnessed, but without `vec_from_boxed_slice_local` | `charge_closure.closure_controls` (`group-without-one-intra-group-harness`) | no member closes |
| G2 | as G1, without `box_try_new_in_owned` (a `Box::drop` harness) | `group-without-the-box-drop-harness` | no member closes |
| G3 | as G1, without a `Buffer` harness | `group-without-a-buffer-harness` | no member closes |
| G4 | as G1, with the external creation site `VecDeque::into_vec` `open` again | `group-with-external-creation-open` | no member closes |
| 4 | `into_inner` releases a different byte count (`Layout::new::<u8>()`) | Kani, `verify_budget_native.py --mutations` (`box-into-inner-release-other-bytes`, `box_into_inner_local`) | detected: `assertion failed: committed(ledger) == ..` in the proof file |
| 5 | the `IntoIter` `Drop` releases to another accounting (`Accounting::Unmetered`) | Kani (`box-into-iter-release-other-policy`, `box_slice_into_iter_local`) | detected: `assertion failed: committed(ledger) == ..` in the proof file |
| 4 | `call_with` releases 0 bytes (`CallRelease { policy, bytes: 0 }`) | Kani (`box-call-release-other-bytes`, `box_call_with_local`) | detected: `assertion failed: committed(ledger) == ..` in the proof file |

A Kani control is detected when its harness fails with an assertion
`committed(ledger) == ..` located in the Box proof file. The new helpers name
the local ledger's `Accounting` `ledger` (and the `&MemoryBudget` `budget`), so
their assertions match that form.

**Product files.** None changed. `src/boxed.rs` and `src/vec.rs` already
declare the two `#[cfg(kani)]` proof modules.

**First failures** (fixed without weakening, rerun):

- `box_c_str_local` and `box_c_str_try_clone_from_local` failed at once with
  "C string literal is not currently supported by Kani". They now build the
  `CStr` with `CStr::from_bytes_with_nul` and assert that this succeeds.
- `box_str_from_texts_local` ran out of memory with two chunks, and
  `box_str_from_chars_local` with every non-empty source tried. Both were
  reduced (above).
- The first `assume_init` call was ambiguous (the sized and slice impls); the
  harness names the type.
- Under the per-owner rule, mapping the `IntoIter`, `AllocationGuard` and
  `CallRelease` sites to harnesses closed those three owners while `Box` was
  open. A first draft therefore kept them `open`, as the step 4 precedent did
  for `Allocation`. The joint group replaced that draft before any count was
  taken.
- A first full `verify_budget_native.py --mutations` run was stopped by hand
  for the group change after about 25 minutes. It did not finish, so it is not
  counted. The run in the check table is a fresh one on the final proof files.

**Checks** (2026-12-01, one at a time, on the final tree):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity (five executables vs `72c1872`) | byte-identical; `codegen_diff.py` 691, 834, 706, 645 and 573 bodies, 0 differing | about 65 s |
| `python3 scripts/verify_budget_native.py --mutations` | PASS: 67 harnesses (63 in `native.log`, 4 with `--features std` in `native-std.log`; 36 Box-file and 17 Vec charge harnesses), every cover satisfied; 13 controls detected (the 3 new Box controls among them) | 35 min 50 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0; `source_closure_complete` true; 64 of 64 mutations detected | 27 min 13 s |
| `python3 scripts/verify_direct_verus.py` (all 35 targets, `--no-cheating`) | PASS | 6 min 42 s |
| `python3 scripts/charge_closure.py --controls` | pass; 11 scanner controls and 4 group closure controls refused | 13 s |
| `python3 scripts/check_unsafe_inventory.py` | exit 0; 607 blocks, 117 + 2 signatures, 42 impls routed | 19 s |
| `test_verify.LedgerBasisTests` | 14 tests OK | 13 s |
| `cargo test --locked --offline` (default; `--all-features`) | 451 passed, 0 failed; 463 passed, 0 failed | 89 s; 35 s |
| `bash scripts/verify.sh` (quick: runner with `test_verify.py`, format, tests, clippy) | PASS (`test_verify.py` 96 tests) | 3 min 49 s |
| certificate counts | 42 / 0 / 919 (above) | 8 s |
| `bash scripts/verify.sh --check docs` | PASS (run after the last edit of this section) | 3 s |

The single-harness runs while the harnesses were being written are not counted
here. The counts are from the fresh `verify_budget_native.py` run above.

Not run in this step: the full certificate campaign
(`scripts/verify_panic_paths.py`), `scripts/check_link_exits.py`,
`verify_shared.py`, loom and `verify_wrapping_memory.py`. No product file
changed, and no file they read changed outside the `#[cfg(kani)]` proof
modules.

**Decisions for the owner** (as first reported; the owner's answers are in the
follow-ups below).

1. The 4 macro bodies are `excluded` by the rule of 2026-12-01, so the group
   cannot close while they exist. Two of them (`downcast`, `error_downcast`)
   expand only inside the library, and the library also expands the other two.
   A rule for these sites is needed, for example harnesses on each library
   expansion with the exported user-site expansions left as they are. Without
   one, the group stays open, and its consume rows stay stated (the 35 Box rows
   and the Vec rows).
2. `Buffer` is kept outside the group, and the group depends on it. This
   differs from the instruction. Putting `Buffer` in the group would take its 3
   proved rows back to stated. Is keeping it outside acceptable?
3. The remaining `open` sites: the `Strong` release (Kani reaches only the
   refusal path of `try_from_box_with`) and the two VecDeque creations of a
   group Vec (VecDeque is not in this step; `try_from_std_in` could be
   harnessed as a creation).
4. The text collector `try_from_fallible_chars_in` is harnessed only with the
   empty source (zero bytes). Is that acceptable as its listed instantiation,
   or should the site stay `open` until a non-empty case fits in memory?

#### Step 5 follow-ups (owner approval of 2026-12-01)

The owner approved five follow-ups to the report above. The binding rules are
unchanged: no product file changed, no `kani::assume`, no stub, and every
harness runs the real functions on the real ledger with unwinding assertions
on and every cover satisfied.

**1. Macro bodies: proved, with no exception rule.** The 4 macro sites are now
`harness`. Each one is mapped to harnesses that run actual expansions of that
macro:

| Macro | Harness | Expansions run | Instantiations |
| --- | --- | --- | --- |
| `box_unsize` | `box_unsize_local` | written in the proof file: `T` to `dyn Any`, `[T; 2]` to `[T]`; the library's own expansion in `Box<[T; N]>::into_slice` | `T = ()`, `u64`; `Budget::Limited` over `local()` |
| `pin_box_unsize` | `box_pin_unsize_local` | written in the proof file: a pinned `[T; 2]` to a pinned `[T]`, then `Pinned::into_inner` | `T = ()`, `u64` |
| `downcast` | `box_downcast_local` | the three library expansions: `Box<dyn Any, P>`, `+ Send`, `+ Send + Sync` | a `u64` erased by `box_unsize!`; refused (`u32`), then accepted (`u64`) |
| `error_downcast` | `box_error_downcast_local` | the three library expansions (`try_from_error_in`, which expands `box_unsize`, and `downcast`) for `dyn Error`, `+ Send`, `+ Send + Sync` | a harness-local `Fault(u64)` error; refused (`Other`), then accepted (`Fault`) |

Each harness checks the charge after every step with `charged`. A refused
downcast returns the owner with its charge, and an accepted one moves the
charge to the concrete owner. Each harness checks that the ledger is back at
its start.

The existing mechanism could not tie a macro site to a harness, because the
inventory has no body row for a macro. The checker was extended minimally:

- `PIN_MACROS` pins the compacted text of each harness-mapped macro body.
- `MACRO_TOKENS` names the text each harness of a macro site must reach, and
  `reach` collects that harness's own item plus the proof-file fns and macros
  it names, transitively. The required texts are `box_unsize!(`,
  `pin_box_unsize!(`, and `.downcast::<` together with `dyn core::any::Any` or
  `dyn core::error::Error`.
- The proof file's own `macro_rules!` case generators are pinned as items.
- The four macro rows are in `CHARGE_ROWS` as `consume` rows of `Box`.

**2. Chars collector.** An empty-only harness checks only a zero-byte charge.
The site and its `CHARGE_ROWS` entry were therefore set back to `open`, and
cheaper constructions were tried. These ran CBMC out of memory with an
arbitrary local ledger:

- the fixed one-char sources `['a']` and `['é']`;
- a harness-local one-char `TryIterator` with an exact size hint;
- `['a']` with the `cadical` solver;
- `['a']` at `#[kani::unwind(3)]`;
- `['a']` over `MemoryBudget::new(kani::any())` with no prior charge;
- `['a']` and `['a', 'é']` over a ledger whose limit and prior charge are
  arbitrary `u8` values.

A fixed ledger state does verify. The site is `harness` again, with these exact
instantiations:

| Harness | Source | Ledger states (limit, prior retained charge) | Result |
| --- | --- | --- | --- |
| `box_str_from_chars_local` | `['a']` (1 byte) | (16, 0) | collected; 1 byte charged, then released |
| `box_str_from_two_chars_local` | `['a', 'é']` (3 bytes; the first reservation, then the growth path in `collect_rest`) | (16, 0) and (16, 14) | (16, 0) collected, 3 bytes charged; (16, 14) refused at the growth, ledger unchanged |

This instantiation is narrower than the other harnesses, which use an arbitrary
limit and prior charge. A second ledger state in the one-char harness also ran
out of memory: (16, 16), and (16, 15) with (0, 0).

`try_from_fallible_texts_in` keeps its one chunk `"ab"` over the arbitrary
`local()` ledger. That is a 2-byte charge, so it is non-zero.

**3. `Strong::try_from_box_with`: still `open`, and the reason is now
established.** The harness tried `Rc<u64>` with an `Unmetered` shared policy
and a fixed local ledger of limit 4096 (room for every header). It classifies
the error of each refusal:

- `Error::Layout` is satisfiable;
- `Allocation`, `Budget` and `Capacity` are unsatisfiable;
- the success cover is unreachable.

The `Layout` error comes from `control_from_value` (`src/shared/convert.rs`).
That function moves the source pointer to the new allocation with `with_addr`,
writes the base pointer into the data component, and then refuses unless
`ptr::eq(result.with_addr(original.addr()), original)`.

A probe harness repeated exactly these pointer operations on two stack values.
Its covers came out as follows:

- "data component written" (`result.addr() == base.addr()`): satisfiable;
- "round trip equal": unsatisfiable;
- "round trip differs": satisfiable.

In Rust, `ptr::eq` compares addresses (and metadata), so the round trip is
equal. In Kani's pointer model the pointer made by `with_addr` keeps the new
allocation's object, so it never equals `original`, which points into the
source object. The function therefore always returns `Error::Layout` under
Kani, before `Box::into_raw_parts` and the release of the Box's charge. The
success branch, with the release, cannot be reached.

The same `control_from_value` serves `Arc`, so `Arc` was not tried separately.
The probes were removed afterwards. The site stays `open` with this reason,
and the release of the Box's charge in that function is not proved.

**4. VecDeque creations.** `VecDeque::into_vec` and `VecDeque::try_from_std_in`
stay `open` for the VecDeque step, which was not started.

**5. Buffer outside the group.** The owner accepted it. `Buffer` stays a
separate owner, closed on its own, and the group needs it closed
(`GROUP_DEPENDS`).

**Closure after the follow-ups.**

| Owner | Sites | Harness | Open | Excluded | Trust |
| --- | ---: | ---: | ---: | ---: | ---: |
| `Box` | 75 | 72 | 1 | 0 | 2 |
| `Buffer` (outside the group; closed) | 6 | 6 | 0 | 0 | 0 |
| `IntoIter`, `AllocationGuard`, `CallRelease`, `Allocation` | 9 | 9 | 0 | 0 | 0 |
| `Vec` | 27 | 23 | 2 | 0 | 2 |
| all | 117 | 110 | 3 | 0 | 4 |

The group's blocking list:

| Before the follow-ups | After |
| --- | --- |
| `box_unsize`, `pin_box_unsize`, `downcast`, `error_downcast` (`excluded`); `Strong::try_from_box_with`, `VecDeque::into_vec`, `VecDeque::try_from_std_in` (`open`) | `Strong::try_from_box_with`, `VecDeque::into_vec`, `VecDeque::try_from_std_in` (`open`) |

The group is still not closed, so no row moves. `CHARGE_ROWS` now has 39 Box
`consume` entries (the 35 above and the 4 macro rows). The certificate counts
are unchanged from before the follow-ups: `pinned-ownership-induction` 42,
`+trust` 0, `premise-stated-not-proved` 919, total 1,196. All 104 Box, Vec and
String rows have the same disposition, compared row by row.

**Controls added.**

| Control | Mechanism | Result |
| --- | --- | --- |
| a macro site's harness removed (`box_downcast_local` deleted) | `charge_closure.controls` (`macro-harness-removed`) | refused: charge harness set changed |
| a macro site's harness no longer expands the macro (`pin_box_unsize!` replaced by `into_inner_unchecked`, `into_slice` and `into_pin`) | `macro-harness-without-expansion` | refused: macro site harness does not expand the macro |
| a macro body changed (`box_unsize` casts the coerced pointer) | `macro-body-changed` | refused: pinned macro body changed |

In the unit test's what-if run, the group stays open while the `Strong` site
is `open` and every other site is harnessed. Once every site is harnessed, it
closes with `+trust`.

**Checks** (fresh, one at a time, on the final tree of the follow-ups):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity (five executables vs `72c1872`) | byte-identical; 691, 834, 706, 645 and 573 bodies, 0 differing | about 65 s |
| `python3 scripts/verify_budget_native.py --mutations` | PASS: 72 harnesses (68 in `native.log`, 4 with `--features std`), every cover satisfied; 13 controls detected | 30 min 31 s |
| `python3 scripts/verify_owner_protocol.py --mutations` (rerun: the proof file under `src` changed, and the run hashes the source tree) | exit 0; `source_closure_complete` true; 64 of 64 mutations detected | 25 min 28 s |
| `python3 scripts/charge_closure.py --controls` | pass; 14 scanner controls and 4 group closure controls refused | 19 s |
| `python3 scripts/check_unsafe_inventory.py` | exit 0; 607 blocks | 3 s |
| `test_verify.LedgerBasisTests` | 14 tests OK | 20 s |
| `cargo test --locked --offline` (default; `--all-features`) | 451 passed, 0 failed; 463 passed, 0 failed | 30 s; 20 s |
| `bash scripts/verify.sh` (quick) | PASS (`test_verify.py` 96 tests) | 3 min 58 s |
| certificate counts | 42 / 0 / 919 / 1,196 | 9 s |
| `bash scripts/verify.sh --check docs` | PASS (run after the last edit of this section) | 3 s |

`verify_direct_verus.py` was not rerun for the follow-ups. Its sources (the
product files and `tools/direct-verus`) did not change; the summary used for
the counts is the fresh run from the step 5 checks above. The single-harness
runs made while the follow-up harnesses were written, and the removed probes,
are not counted.

### Step 6: the VecDeque owner (2026-12-02)

On 2026-12-02 the owner approved bringing the VecDeque owner into the joint
induction group of step 5, by the same method. The goal is to close the two
Vec creation sites in VecDeque code, `VecDeque::into_vec` and
`VecDeque::try_from_std_in`. The binding rules are unchanged:

- no product behaviour change;
- no `kani::assume` and no stub;
- unwinding assertions on;
- every cover satisfied;
- heavy checks run one at a time.

**Decisions recorded (owner, 2026-12-02).**

- (a) The fixed-ledger harnesses of the chars collector (step 5 follow-up 2)
  count as harnesses. They are the same kind of fixed-instance verification as
  every other harness. Their instantiation, fixed ledger (16, 0) and (16, 14),
  is stated as narrower than the arbitrary ledger. The same holds for the
  fixed-ledger VecDeque harnesses below.
- (b) `Strong::try_from_box_with` stays `open`, with no product change. It is
  deferred to the shared step, where another tool (direct Verus) will be tried.

**Survey.** The VecDeque charge fields are `ptr`, `cap` and `policy`. The bytes
of the charge are `cap.layout().size()`, that is `capacity * size_of::<T>()`.
The fields are private to the deque module (`src/deque.rs`, `src/deque/**`).

Through the scanner inventory, the checker finds 11 writer sites:

| Site | Kind |
| --- | --- |
| the literals in `new`, `empty`, `from_vec` and `clone_to` (`src/deque/traits.rs`) | constructor (4) |
| `self.ptr` and `self.cap` in `grow` and in `try_shrink_to` | write (4) |
| `mem::swap(self, &mut replacement)` in `try_clone_from` | whole-owner exchange (1) |
| `ptr::read(&owner.policy)` in `into_vec` | extraction (1) |
| `Allocation` in `VecDeque::drop` | release guard, keyed `DequeAllocation` (1) |

Other writes in the deque module change only `head` and `len`, not the
charge. `IntoIter`, `Drain` and the edit guards hold a `VecDeque` or a
`&mut VecDeque` and write no charge field.

There are no deque macros naming the charge words. There is no
`from_raw_parts` or `into_raw_parts` of VecDeque itself. The `Vec` sites in
deque code (`.into_raw_parts()` in `from_vec`; `Vec::from_raw_parts` in
`into_vec` and `try_from_std_in`) were already in the table.

`VecDeque` and `DequeAllocation` are now members of `GROUP`, and the three Vec
sites are inside the group.

**Checker additions** (`scripts/charge_closure.py`), as for the vec module:

- struct literals of `VecDeque` in the deque module (the deque `IntoIter` is
  not the Box slice `IntoIter`);
- assignments to `ptr`, `cap`, `policy` or `*self`;
- `&mut` borrows or pattern bindings of these words, only as arguments of a
  recorded exchange;
- every `swap`, `replace` or `take` call. One reviewed exception is written in
  the code: `ptr::swap(self.slot(a), self.slot(b))` in `VecDeque::swap`, which
  exchanges two initialized elements and names no charge word;
- `Allocation` constructions;
- `ptr::read` of a charge field;
- macros naming these words.

The third proof file `src/deque/charge_proofs.rs` is pinned like the others.
Its harnesses are named `deque::proofs::charge::..`. It is declared in the
`#[cfg(kani)]` file `src/deque/proofs.rs`, so no product file changed.

A first draft declared it in `src/deque.rs` instead. `scripts/verify_deque.py`
pins that file whole (its reviewed caller/ownership correspondence), so
`verify_owner_protocol.py --mutations` refused the draft: "VecDeque
caller/ownership correspondence requires review". The declaration was moved,
`src/deque.rs` is byte-identical to `7c6223d` again, and the review pin was not
touched.

**Harnesses** (`src/deque/charge_proofs.rs`; 13 actual-Rust Kani harnesses).
`charged(owner, ledger, base)` checks that `cap.layout().size() == capacity *
size_of::<T>()`, that the committed bytes are `base` plus that size, and that
the policy names the ledger. It runs after every step, on success and on
refusal. Each harness checks that the ledger is back at its start.

| Harness | Product functions | Instantiations |
| --- | --- | --- |
| `deque_new_unmetered` | `new`, `try_push_back` | `T = u64` and `()`; `Unmetered` |
| `deque_new_in_local` | `empty` (`new_in`, `with_limit_in`), `try_push_back`, `try_push_front` (growth from nothing, then reallocation), `Drop` | `T = ()`, `u64`; `LengthLimit(any)`; `Budget::Limited` over the arbitrary local ledger |
| `deque_grow_unwrapped_fixed` | `grow` by `try_reserve(1)` and `try_reserve_exact(2)` from a full ring of capacity 3 at head 0 | `u64`; fixed ledger (256, 0), and (40, 0) refusing |
| `deque_grow_wrapped_fixed` | `grow` by `try_reserve(1)` from a full wrapped ring (capacity 3, head 2), with the rearranging copy | `u64`; (256, 0) and (40, 0) |
| `deque_grow_wrapped_exact_fixed` | as above, by `try_reserve_exact(2)` | `u64`; (256, 0) and (40, 0) |
| `deque_shrink_fixed` | `try_shrink_to(0)` after `pop_front` or `pop_back` (unwrapped, capacity 3 to 2) | `u64`; (256, 0), and (30, 0) refusing |
| `deque_shrink_wrapped_fixed` | as above from the wrapped ring after `pop_front` (normalize; on refusal, the ring is restored) | `u64`; (256, 0) and (30, 0) |
| `deque_shrink_wrapped_back_fixed` | as above after `pop_back` | `u64`; (256, 0) and (30, 0) |
| `deque_try_clone_fixed` | `try_clone` (`clone_to`, the copy-witness path) | `u64`, length 1; (256, 0), and (36, 0) refusing the copy |
| `deque_vec_round_trip_fixed` | `from_vec`, `into_vec`, `from_vec`, `into_std` | `T = ()`, `u64`; Vec capacity 3, length 2; (256, 0) |
| `deque_vec_round_trip_wrapped_fixed` | as above, with a `push_front` that wraps the ring before `into_vec` (normalize) | `u64`; (256, 0) |
| `deque_try_from_std_in_local` | `try_from_std_in` (admission, `Vec::from_raw_parts`, `from_vec`), accepted and refused | std `VecDeque<()>` and `<u64>` with capacity 2: one value, or two with a `push_front` (wrapped); `Budget::Limited` over the arbitrary local ledger |
| `deque_try_from_std_in_owned` | as above | std `VecDeque<u64>`, wrapped; `OwnedBudget` (arbitrary limit and prior charge) |

"(l, p)" means a ledger of limit `l` after a retained prior charge of `p`
bytes. The fixed states are listed, and each refusing state is covered by a
satisfied cover.

**Bounded or not covered** (listed, not claimed):

- Over the arbitrary local ledger, CBMC ran out of memory (the machine's
  15 GB) for:
  - grow, unwrapped and wrapped;
  - shrink (after 945 s);
  - `try_clone`;
  - `try_clone_from` with lengths (1, 1);
  - the Vec round trip.

  The wrapped shrink was stopped by hand after 611 s; it was not a pass. These
  harnesses therefore run over fixed ledgers, as decision (a) allows. Only
  `deque_new_in_local` and the two std adoptions use an arbitrary ledger.
- The exchange in `try_clone_from` (`mem::swap(self, &mut replacement)`) stays
  `open`. It is reached only for an element type without a copy witness (with
  one, the copy path reuses the storage). That type's clone path (`clone_to`:
  `into_vec`, `Vec::try_extend_cloned`, `from_vec`) ran CBMC out of memory for
  a one-byte `TryClone` at length 1 in every case tried:
  - fixed ledger (256, 0) and (8, 0);
  - `#[kani::unwind(5)]`, `(3)` and `(2)`;
  - `try_clone_from` with lengths (1, 1).

  For the same reason, the clone path without a copy witness is not covered.
  `clone_to`'s literal is covered by the copy-witness path.
- As in the earlier steps: concurrent and `&P` policies.

**Closure** (117 sites before, 128 after):

| Owner | Sites | Harness before | Harness after | Open before | Open after | Trust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `Box` | 75 | 72 | 72 | 1 | 1 | 2 |
| `Buffer` (outside the group; closed) | 6 | 6 | 6 | 0 | 0 | 0 |
| `IntoIter`, `AllocationGuard`, `CallRelease`, `Allocation` | 9 | 9 | 9 | 0 | 0 | 0 |
| `Vec` | 27 | 23 | 25 | 2 | 0 | 2 |
| `VecDeque` (new) | 10 | - | 9 | - | 1 | 0 |
| `DequeAllocation` (new) | 1 | - | 1 | - | 0 | 0 |
| all | 117 → 128 | 110 | 122 | 3 | 2 | 4 |

The Vec extraction site `.into_raw_parts()` in `VecDeque::from_vec` was
mapped in step 5 by `out` (an extraction out of the group). It is now an
ordinary intra-group `harness` entry. The `out` helper stays in the checker,
unused.

**Group blocking list.**

| Before step 6 | After step 6 |
| --- | --- |
| `Strong::try_from_box_with` (`open`), `VecDeque::into_vec` (`open`), `VecDeque::try_from_std_in` (`open`) | `Strong::try_from_box_with` (`open`, deferred by decision (b)), `VecDeque::try_clone_from` exchange (`open`, out of memory) |

The two Vec creation sites in VecDeque code are closed. The group is still not
closed.

**What-if run** (not a certificate result; local
`target/verification/i16/unit2/box/counts/whatif.py`). The two open group sites,
`Strong::try_from_box_with` and the `try_clone_from` exchange, are taken as
harnessed, using the fresh summaries of this step:

- The whole group closes.
- 55 rows move from `premise-stated-not-proved` to
  `pinned-ownership-induction+trust`; none moves without `+trust`. The group
  has the 4 trust sites (`Box::from_raw_parts`, `from_raw`,
  `Vec::from_raw_parts`, `String::from_raw_parts`).
- 54 of the 55 are in the Box and Vec files:

  | Contract | Rows |
  | --- | ---: |
  | `transferred_credit` | 47 |
  | `released_credit` | 3 |
  | `allocation_credit` | 2 |
  | `reallocation_credit` | 2 |

  By file: `boxed.rs` 2, `call.rs` 3, `foreign.rs` 11, `owned.rs` 10,
  `pinned.rs` 1, `slice.rs` 4, `string.rs` 9, `text.rs` 2, `traits.rs` 2,
  `vec.rs` 5, `vec/convenience.rs` 1, `vec/ownership.rs` 4.
- The 55th is among the 14 String rows, which are counted apart from the
  obligation rows.
- 12 rows in these files would still be stated (first recorded here as 11;
  `Pinned::from_std` has 2 rows, corrected in "Step 6, row bindings"):
  - the rows inside the public `unsafe` constructors (`Box::from_raw_parts` 3,
    `from_raw`, `Vec::from_raw_parts`);
  - five `Pinned` functions without `CHARGE_ROWS` entries (`as_ref`,
    `as_mut`, `into_pin`, `into_std`, `from_std` 2), 6 rows;
  - one `src/vec.rs` drop row, keyed to the Drop-local `Allocation` impl and
    not in `CHARGE_ROWS`.

The certificate counts are unchanged, because the group is not closed.

**Rows.** The certificate binds no row of the four credit contracts in
`src/deque.rs`. Its storage sites use the `deque_*` caller contracts of their
own area. No new row binding was added, and `CHARGE_ROWS` is unchanged.

**Counts.**

| Disposition | Before (`7c6223d`) | After |
| --- | ---: | ---: |
| `pinned-ownership-induction` | 42 | 42 |
| `pinned-ownership-induction+trust` | 0 | 0 |
| `premise-stated-not-proved` | 919 | 919 |
| total | 1,196 | 1,196 |

The counts come from the certificate's own `obligations`, with the fresh
`budget-native`, `owner-protocol` and `vec-deque` summaries of this step. The
direct-Verus summary is reused: its sources did not change. The other areas'
summaries are reused as before. All 104 Box, Vec and String rows keep their
disposition, compared row by row.

**`deque_*` contracts.** The VecDeque storage sites are bound to the `deque_*`
caller contracts of their own area, which `verify_deque.py` checks. The new
harnesses check charges, not those contracts' index and initialization
premises, so no `deque_*` row could move under an approved basis by these
harnesses. None was moved.

**Controls.**

| Control | Mechanism | Result |
| --- | --- | --- |
| a new unharnessed writer of a deque charge field (`self.cap = self.cap;` in `try_shrink_to_fit`) | `charge_closure.controls` (`deque-new-charge-field-writer`) | refused: charge site without an entry |
| a `&mut` borrow of a deque storage word (`let _words = &mut self.cap;`) | `deque-storage-word-borrowed` | refused: borrow of a charge field |
| the group without one VecDeque harness (`deque_grow_unwrapped_fixed`) | `charge_closure.closure_controls` (`group-without-a-deque-harness`) | no member closes |
| `VecDeque::drop` releases `Layout::new::<u8>()` | Kani, `verify_budget_native.py --mutations` (`deque-release-other-bytes`, `deque_new_in_local`) | detected: `assertion failed: committed(ledger) == ..` in `src/deque/charge_proofs.rs` |
| `VecDeque::drop` releases to `Accounting::Unmetered` | Kani (`deque-release-other-policy`, `deque_new_in_local`) | detected: `assertion failed: committed(ledger) == ..` in `src/deque/charge_proofs.rs` |
| `grow` reallocates from `Layout::new::<T>()` (one element; same alignment) as the old layout | Kani (`deque-reallocate-other-bytes`, `deque_grow_wrapped_fixed`) | detected: `assertion failed: committed(ledger) == ..` in `src/deque/charge_proofs.rs` |

The `group-with-external-creation-open` control now marks the `into_vec`
creation site `open` by hand, because no external creation site is left in
the table.

**Checks** (fresh, one at a time, on the final tree):

| Check | Result | Time |
| --- | --- | ---: |
| byte identity (five executables vs `72c1872`) | byte-identical; 691, 834, 706, 645 and 573 bodies, 0 differing | about 65 s |
| `python3 scripts/verify_budget_native.py --mutations` | PASS: 85 harnesses (81 plus 4 with `--features std`; 13 VecDeque), every cover satisfied; 16 controls detected (the 3 VecDeque controls among them) | 44 min 3 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0; `source_closure_complete` true; 64 of 64 mutations detected | 25 min 55 s |
| `python3 scripts/verify_deque.py --kani --mutations` (its inputs changed: `src/deque/proofs.rs`) | pass, `complete` true; 9 Kani harnesses, 11 controls | 11 min 17 s |
| `python3 scripts/charge_closure.py --controls` | pass; 16 scanner and 5 group closure controls refused | 19 s |
| `python3 scripts/check_unsafe_inventory.py` | exit 0; 607 blocks | 56 s |
| `test_verify.LedgerBasisTests` | 14 tests OK | 19 s |
| `cargo test --locked --offline` (default; `--all-features`) | 451 passed, 0 failed; 463 passed, 0 failed | 121 s; 106 s |
| `bash scripts/verify.sh` (quick) | PASS (`test_verify.py` 96 tests) | 3 min 54 s |
| certificate counts | 42 / 0 / 919 / 1,196 | 9 s |
| `bash scripts/verify.sh --check docs` | PASS (run after the last edit of this section) | 3 s |

`verify_direct_verus.py` was not rerun: its sources did not change, and its
summary is reused.

Runs that are not counted:

- the single-harness runs made while the harnesses were being written;
- the out-of-memory runs listed above;
- a `verify_owner_protocol.py` run on the first draft, which failed: the
  `src/deque.rs` review pin, as described above;
- a `verify_deque.py` run without `--kani` on the moved draft. It passed, but
  with `complete` false.

#### Step 6 follow-ups (owner approval of 2026-12-02)

The owner approved two follow-ups:

- **A.** Split the `VecDeque::try_clone_from` exchange with Kani verified
  function contracts. A contract may replace a call only through
  `#[kani::proof_for_contract]` and `#[kani::stub_verified]`.
- **B.** Investigate a Kani-evaluable form of the check in
  `control_from_value`. This is an investigation only, with no product change.

No product file, pin or harness changed in this follow-up, so the closure
table, the group's blocking list and the certificate counts are as at the end
of step 6. The blocking list is still `Strong::try_from_box_with` and the
`VecDeque::try_clone_from` exchange. The group is not closed, and the counts
are still 42 / 0 / 919 / 1,196.

**A. Stopped at the first constraint.** The contract has to be an attribute
on `clone_to` in `src/deque/traits.rs`. `scripts/verify_deque.py` pins that
file whole, by sha256, as its reviewed caller/ownership correspondence.

I copied the deque sources to a disposable directory and added a single
`#[cfg_attr(kani, kani::ensures(..))]` line to `clone_to`. `verify_deque.bindings`
then refused: "VecDeque caller/ownership correspondence requires review". As
instructed, the work stopped there, and the pin was not edited.

A second obstacle was measured in a standalone probe crate, outside the
repository. Its function `make() -> Vec<u8>` has an `ensures`; it has a
`proof_for_contract` harness and a harness with `stub_verified(make)`. Kani
refused to compile the stub use: "`std::vec::Vec<u8>` doesn't implement
`kani::Arbitrary` ... The return type must also implement the Arbitrary trait
if you are checking recursion or using verified stub", and "All objects in the
modifies clause must implement the Arbitrary".

The same requirement applies to every candidate piece. All of them return or
modify an owner that holds a heap allocation and a policy borrowing the
ledger:

- `clone_to` returns `Result<VecDeque<T, P, L>, Error>` and charges the ledger;
- `Vec::try_extend_cloned` modifies `&mut Vec<T, P, L>` and the ledger;
- `into_vec` and `from_vec` move the owner.

A verified stub would have to produce these values, the ledger among them,
from `kani::Arbitrary`. The charge facts would then be assumed of an arbitrary
value, not established. This was observed in the probe; no `Arbitrary`
implementation for these owners was attempted. The exchange site stays
`open`.

**B. `control_from_value` (`src/shared/convert.rs`).** The original check is:

- `original` is the source pointer, with the source's metadata, moved to the
  address `base ^ 1`;
- `result` is that pointer with its first pointer-sized word overwritten by
  `base`.

It then refuses unless two conditions hold:

1. `result.addr() == base.addr()`: the first word is the data address.
2. `ptr::eq(result.with_addr(original.addr()), original)`: after the address
   is restored, `ptr::eq` compares address and metadata (the slice length, or
   the vtable address for `dyn`), so the write left the metadata unchanged.
   For a sized `T` the pointer is thin, and condition 2 always holds.

Under Kani, condition 2 is always false: the pointer made by `with_addr` keeps
the new allocation's object (step 5, follow-up 3).

The candidate keeps condition 1. In place of condition 2, it compares every
representation word after the first word of `result` and `original`, read as
`usize`: `for i in 1..words`, where `words` is the size of the pointer in
words. Under the pinned data-first ABI, those words are exactly the metadata:
none for a thin pointer, one `usize` for a slice or `str`, and one vtable
pointer for `dyn`. Comparing their bits equals `ptr::eq`'s metadata
comparison, and the address part of `ptr::eq` is equal by construction. Under
a metadata-first layout, condition 1 fails first (the data word still holds
`base ^ 1`), in both forms.

In a disposable copy with the candidate, Kani reaches the success branch of
`try_from_box_with`, including the release of the Box's charge, and the ledger
checks hold:

- `Rc<u64>` and `Rc<[u64]>` over a fixed ledger of limit 4096: 2 of 2 covers
  satisfied;
- `Rc<u64>` over the arbitrary local ledger: 1 of 1 cover satisfied.

**Machine code: not identical.** I built a release probe binary (v0 mangling)
against `09108f5` and against the copy with the candidate. It instantiates
`try_from_box_with` for `Rc<u64>`, `Arc<u64>`, `Rc<[u64]>`, `Arc<str>`,
`Arc<dyn Any + Send + Sync>` and `Rc<dyn Any>`.

`codegen_diff.py` reports 531 functions the same and 6 different:

| Probe | Instructions before | After |
| --- | ---: | ---: |
| `probe_rc_sized` | 86 | 61 |
| `probe_arc_sized` | 72 | 48 |
| `probe_rc_slice` | 86 | 79 |
| `probe_arc_str` | 98 | 75 |
| `probe_rc_dyn` | 70 | 110 |
| `probe_arc_dyn` | 69 | 109 |

In the base build, the original check is not folded away for a sized `T`: the
code keeps a constant `mov $0x1,%al; test %al,%al; jne` and the `Error::Layout`
path. The candidate removes them. For `dyn`, the base build calls an outlined
`Strong<dyn Any, LocalCount>::try_from_box_with` (93 instructions), which the
candidate build inlines into the probe.

Both probe binaries converted all 6 values and left the ledger at 0. No
product change was applied or committed; the candidate exists only in the
disposable copy under the session scratchpad.

#### Step 6, row bindings (owner approval of 2026-12-02)

The owner approved binding the Box and Vec rows that the step 6 what-if run
left stated for reasons of our own. The step 6 text counted 11 such rows; the
correct number is 12, because `Pinned::from_std` has two rows. The two open
group sites (`Strong::try_from_box_with` and the `VecDeque::try_clone_from`
exchange) were not worked on and stay open.

No product behaviour changed. The only file under `src/` that changed is the
cfg(kani) proof file `src/boxed/charge_proofs.rs`. The byte check against
`72c1872` reports the same 691 / 834 / 706 / 645 / 573 functions and 0
different.

**1. Rows inside the public unsafe constructors (5 rows).** The binding
follows the precedent of `string_raw_parts_caller`: the item is the fixed
trust-boundary item `public-unsafe-caller`, and the status is `trust-boundary`.
These rows are bound to the shared contract `transferred_credit`, so the
binding is per row, not per contract. `scripts/premise_status.py` adds:

- `TRUST_BOUNDARY_ROWS`: (file, impl, function) -> item;
- `TRUST_ROW_TEXT`: the pinned text of each function, with whitespace removed,
  and the contracts it binds;
- `trust_row()`, called by `disposition()`;
- `check_trusted_rows()`, called by `check_trusted()`.

A row is `trust-boundary` only when its function's mark
`trust-doc:<file>|<function>` is in the verified set. The certificate adds
that mark only for a function whose `# Safety` section states its
`TRUST_DOCS` clause on the source (`charge_closure.stated_safety_clauses`;
`safety_docs` is the same check, used as an assertion). `check_trusted_rows`
refuses any of the following:

- an item outside the fixed list;
- a function without a `TRUST_DOCS` clause;
- a function that is not a `pub unsafe fn` with exactly the pinned text;
- a contract that is not one of the four credit contracts.

| Row | Before | After | Reason |
| --- | --- | --- | --- |
| `Box::from_raw_parts` field `ptr` (`src/boxed/owned.rs:28`) | stated | `trust-boundary` | The premise of `transferred_credit` is that `policy` owns the charge of the full `Layout::for_value(T)` allocation. That is exactly the `# Safety` clause "`policy` must own the existing charge for the full allocation". The body only stores the caller's words. |
| `Box::from_raw_parts` field `policy` (`:29`) | stated | `trust-boundary` | Same. |
| `Box::from_raw_parts` field `marker` (`:30`) | stated | `trust-boundary` | Same. |
| `Vec::from_raw_parts` capacity word (`src/vec/ownership.rs:38`) | stated | `trust-boundary` | The premise is a charge of exactly `capacity * size_of::<T>()` bytes held by `policy`, which is the `# Safety` clause word for word. The body stores the caller's words. The library callers (`String::from_raw_parts`, `try_into_flattened`, `VecDeque::into_vec`, `VecDeque::try_from_std_in`) are group closure sites in their own right. |
| `Box::from_raw` (`src/boxed/owned.rs:137`) | stated | stated | The premise is more than the caller's promise. The caller promises storage "without a budget charge", but the new policy is the literal `Unmetered`, which the library chose. That it names no ledger is a library fact (proved by the `policy_spec` harness), not the caller's promise. |

**2. The `Pinned` functions (6 rows).** `CHARGE_ROWS` gains five consume rows
of the owner `Box`; `Pinned`'s only field is a `Box`:

- `Box::into_pin`, `Pinned::as_ref` and `Pinned::as_mut`, with the new harness
  `box_pinned_local`;
- `Pinned::into_std` and `Pinned::from_std` (2 rows), with the new harness
  `box_pinned_unmetered_std`.

Their bodies are pinned in `PIN_BODIES`, and the harnesses and their helpers
`pinned` and `pinned_std` are pinned in `PIN_HARNESSES`. They are actual-Rust
Kani harnesses on the real functions, with no `kani::assume` and no stub:

| Harness | Instantiation | Checks | Result |
| --- | --- | --- | --- |
| `box_pinned_local` | `T = ()` and `u64`, `P = Budget::Limited` over the arbitrary local ledger | `into_pin`, `as_ref` and `as_mut` keep exactly the allocation bytes committed; then either `into_inner` returns an owner that holds them (`charged`), or the dropped `Pinned` releases them; committed bytes back at the start | verified, 0 of 471 checks failed, 4 of 4 covers, 5.3 s |
| `box_pinned_unmetered_std` | `T = ()` and `u64`, `P = Unmetered` | `into_pin`, `into_std`, `from_std`, `as_ref`, `into_inner`; the owner names no ledger before and after (`uncharged`) | verified, 0 of 453 checks failed, 2 of 2 covers, 0.6 s |

The 2 unreachable checks in each run are core library assertions
(`fmt::Arguments::from_str`, `Layout::max_size_for_alignment`).

These are consume rows, so they move only when the group closes.

**3. The `src/vec.rs` release row (1 row).** The `released_credit` row at
`src/vec.rs:664` is in the `Drop` impl of the struct `Allocation` that is local
to `Vec::drop`, so its key is `('src/vec.rs', 'Allocation', 'drop')`.
`CHARGE_ROWS` gains exactly that key: a consume row of the closure owner
`Allocation`, with the `Vec::drop` harnesses (`VEC_DROP`). Its body is pinned.
The matching of other rows is unchanged. `test_step6_row_bindings` shows that
wrong keys are still refused even with the group closed:

- the same context and function in `src/deque.rs` or `src/vec/ownership.rs`;
- another function (`new`);
- the context `AllocationGuard`;
- `into_pin` under the context `Vec`.

**Controls.** `charge_closure.py --controls` runs `trust_row_controls`. Its
four controls are all refused:

- `trust-row-without-box-clause` and `trust-row-without-vec-clause`: on a copy
  with the clause reworded in the `# Safety` section, the row returns to
  `premise-stated-not-proved`;
- `trust-row-unlisted-function` (`from_raw`) stays stated;
- `trust-row-other-contract`: a `released_credit` row in a listed function is
  not `trust-boundary`.

`test_step6_row_bindings` also checks:

- without the mark the rows are stated, and without the contract they are
  unproved;
- a changed body, an item outside the list or an unlisted function is refused;
- each new harness is required for its rows in the what-if.

**Counts** (certificate obligations, local count with the fresh
`budget-native` and `owner-protocol` summaries of this step; the other area
summaries and the direct-Verus summary are reused, their sources unchanged):

| Disposition | Before (`abcd6e6`) | After |
| --- | ---: | ---: |
| `trust-boundary` | 1 | 5 |
| `pinned-ownership-induction` | 42 | 42 |
| `pinned-ownership-induction+trust` | 0 | 0 |
| `premise-stated-not-proved` | 919 | 915 |
| total | 1,196 | 1,196 |

The four rows that move now are the `from_raw_parts` rows: they do not depend
on the group.

**What-if run** (not a certificate result; the two open group sites taken as
harnessed):

- 62 rows move from stated to `pinned-ownership-induction+trust`: the 55 of
  step 6 and the 7 rows bound here;
- by contract: `transferred_credit` 54, `released_credit` 4,
  `allocation_credit` 2, `reallocation_credit` 2;
- the stated count would be 853;
- one Box/Vec credit row would still be stated: `Box::from_raw`, for the reason
  in the table above.

**Checks** (fresh on this tree; the container restarted during the first
`verify_owner_protocol` run, which was lost and rerun):

| Check | Result | Time |
| --- | --- | --- |
| byte check against `72c1872` | same 691 / 834 / 706 / 645 / 573, different 0 | 1 min |
| `cargo kani` on the two new harnesses | both verified, covers 4/4 and 2/2 | 43 s |
| `python3 scripts/charge_closure.py --controls` | pass; 16 scanner, 5 group closure and 4 trust row controls refused | 20 s |
| `python3 scripts/verify_budget_native.py --mutations` | exit 0; 87 harnesses (85 + 2), 16 controls detected | 33 min 26 s |
| `python3 scripts/verify_owner_protocol.py --mutations` (rerun after the restart) | exit 0, pass, `source_closure_complete` true | 19 min 31 s |
| `python3 scripts/check_unsafe_inventory.py` | OK | under 1 min |
| `test_verify.LedgerBasisTests`, `test_verify.PremiseTests` | 15 and 12 tests OK | 31 s |
| `cargo test` (default; `--all-features`) | 451 and 463 passed | a few min |
| `bash scripts/verify.sh` | PASS, 97 runner tests | 2 min 45 s |
| `bash scripts/verify.sh --check docs` | PASS | under 1 min |

#### Step 6, the unrolled exchange harness (owner approval of 2026-12-06)

The owner approved option (a) of the memory measurement of the
`VecDeque::try_clone_from` exchange. With the product loop contracts
(`--cfg jzap_loop_contracts`), the clone path of an element type without a copy
witness (`clone_to`: `into_vec`, `Vec::try_extend_cloned`, `from_vec`) ran CBMC
past a 12 GB address-space cap while converting the formula, at unwind 2, 3, 5
and 8, with cadical, minisat and DIMACS output alike. The extra cost is the
write-set instrumentation of the contracted loop in `try_resize_with_init`
(4,380 write-set assignment checks in the symbolic execution output, none in
the passing Vec harness of a similar size). Without that cfg the loops are
unrolled, and the same exchange verifies in under 0.5 GB.

**Basis, recorded exactly.** The site entry, the charge-closure summary, the
budget-native summary and this section carry the same text:

> unrolled without the loop contract, unwinding assertions on, unwind 8,
> length 1 / (0, 1), fixed ledger (256, 0)

It is a run of the build without the loop contracts, for the listed fixed
instance. It is not a run of the contract configuration, and it says nothing
about other lengths, other ledgers or the arbitrary local ledger (which ran out
of memory even without the cfg).

No product behaviour changed. The only file under `src/` that changed is the
cfg(kani) proof file `src/deque/charge_proofs.rs`. The byte check against
`72c1872` reports the same 691 / 834 / 706 / 645 / 573 functions and 0
different.

**Harness** `deque::proofs::charge::deque_try_clone_from_exchange_fixed`
(`#[kani::unwind(8)]`; the swap of a whole owner,
`swap_nonoverlapping_chunks::<8>`, needs 7). Its element `Token` is one byte,
with a `TryClone` impl and no copy witness, so `try_clone_from` takes the
exchange. The helper `exchange` builds a target ring and a source ring, then
checks the charge after every step:

- each ring charges exactly its capacity layout (growth minimum 8 bytes);
- the source's charge stays beside the target's throughout;
- on success the lengths are equal and the target holds exactly the
  replacement's charge (the exchanged-out storage is released);
- on refusal the target keeps its length and its own charge;
- after the source and then the target are dropped, the committed bytes are back
  at their start.

| Case | Ledger | Cover |
| --- | --- | --- |
| lengths (1, 1) | fixed (256, 0) | "exchanged (1, 1)" |
| lengths (1, 1) | fixed (16, 0): both rings hold 8 bytes, the replacement's 1 is refused | "refused (1, 1)" |
| lengths (0, 1) | fixed (256, 0) | "exchanged (0, 1)" |
| lengths (0, 1) | fixed (8, 0) | "refused (0, 1)" |

No `kani::assume` and no stub. The harness, `exchange`, `tokens` and
`Token::try_clone` are pinned in `PIN_DEQUE_HARNESSES`, and the body of
`VecDeque::try_clone_from` in `PIN_BODIES`. Every item is marked
`#[cfg(not(jzap_loop_contracts))]`, so none of them exists in the build with
the loop contracts.

**Runner.** `scripts/charge_closure.py` adds `UNROLLED_HARNESSES` (harness ->
unwind bound and basis), `UNROLLED_MARK` and the site helper `unrolled`, which
puts the basis on the site entry. `check_harnesses` refuses:

- a marked harness that is not listed, or a listed harness that is not marked;
- a listed harness with another `#[kani::unwind]` bound, or one that is
  std-gated.

`scripts/verify_budget_native.py` runs three Kani invocations (`plan`): the
loop-contract one, the `--features std` one, and a third without RUSTFLAGS for
the listed harnesses only, in its own target directory
(`target/kani-unrolled`). `check_plan` refuses:

- a harness run twice or not at all;
- a harness outside `UNROLLED_HARNESSES` run without the cfg, or a listed one
  run with it;
- RUSTFLAGS other than `--cfg jzap_loop_contracts`;
- a command not of the pinned form, or any flag that could turn unwinding
  assertions off (`--no-unwinding-checks`, `--cbmc-args`, and the like), in a
  command or in `Cargo.toml`.

`check_logs` checks that each log ran exactly the harnesses of its invocation.

**Controls.**

- `charge_closure.py --controls`, three new scanner controls, all refused:
  - `unrolled-harness-unmarked` (the mark removed);
  - `unrolled-harness-bound-changed` (`unwind(8)` to `unwind(2)`);
  - `unrolled-mark-on-another-harness` (the mark on `deque_try_clone_fixed`).
- `verify_budget_native.py`, five plan controls on every run, all refused:
  - `unlisted-harness-without-loop-contracts`;
  - `listed-harness-with-loop-contracts`;
  - `unwinding-checks-off` (`--no-unwinding-checks`);
  - `unwinding-assertions-off-by-cbmc-args`;
  - `unwinding-checks-off-in-cargo-toml`.
- `verify_budget_native.py --mutations`, one Kani control:
  `unrolled-unwind-too-small`. On a copy with `unwind(2)`, the unrolled
  invocation must fail, and every failure must be an unwinding assertion. The
  failure is in `swap_nonoverlapping_chunks::<8>`. This shows that the
  assertions are on in that invocation.

**Harness result** (the unrolled invocation of `verify_budget_native.py`):
verified, 0 of 1,344 checks failed (18 unreachable), 4 of 4 covers satisfied,
21.2 s verification time. The control `unrolled-unwind-too-small` failed only
on the unwinding assertion of `swap_nonoverlapping_chunks::<8>`
(`unwinding assertion loop 0`).

**Group status.** The exchange site is now `harness`, with the basis above on
its entry. The group is still not closed.

| Before | After |
| --- | --- |
| `Strong::try_from_box_with` (`open`), `VecDeque::try_clone_from` exchange (`open`, out of memory) | `Strong::try_from_box_with` (`open`, not decided) |

`Strong::try_from_box_with` was not worked on.

**Counts** (certificate obligations, local count with the fresh
`budget-native`, `owner-protocol` and `vec-deque` summaries of this step; the
other area summaries and the direct-Verus summary are reused, their sources
unchanged). No row moves: the group is still open.

| Disposition | Before (`75103da`) | After |
| --- | ---: | ---: |
| `trust-boundary` | 5 | 5 |
| `pinned-ownership-induction` | 42 | 42 |
| `pinned-ownership-induction+trust` | 0 | 0 |
| `premise-stated-not-proved` | 915 | 915 |
| total | 1,196 | 1,196 |

**What-if run** (not a certificate result): with `Strong::try_from_box_with`,
the one remaining open group site, taken as harnessed, the whole group closes.
62 rows move from stated to `pinned-ownership-induction+trust`, the same 62 as
in "Step 6, row bindings". The stated count would be 853. The one Box/Vec
credit row still stated is `Box::from_raw`.

**Checks** (fresh on this tree, run one at a time):

| Check | Result | Time |
| --- | --- | --- |
| byte check against `72c1872` | same 691 / 834 / 706 / 645 / 573, different 0 | 1 min |
| `python3 scripts/charge_closure.py --controls` | pass; 19 scanner, 5 group closure and 4 trust row controls refused | 20 s |
| `python3 scripts/verify_budget_native.py --mutations` | exit 0; 88 harnesses (83 with the loop contracts, 4 std, 1 unrolled); 17 Kani controls detected, 5 plan controls refused | 37 min 39 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0, pass, `source_closure_complete` true | 22 min 40 s |
| `python3 scripts/verify_deque.py --kani --mutations` | exit 0, pass, complete; 9 harnesses, 11 controls | 9 min 55 s |
| `python3 scripts/check_unsafe_inventory.py` | OK | 18 s |
| `test_verify.LedgerBasisTests`, `test_verify.PremiseTests` | 16 and 12 tests OK | 32 s |
| `cargo test` (default; `--all-features`) | 451 and 463 passed | 35 s and 31 s |
| `bash scripts/verify.sh` | PASS, 98 runner tests | 3 min 3 s |
| `bash scripts/verify.sh --check docs` | PASS | under 1 min |

The first `verify_owner_protocol.py` attempt stopped after 0 s because the
Verus path was not set in the shell (`/workspace/.devtools` is absent in this
container). It was rerun with the cached toolchain paths, and that run is the
one reported.

#### Step 6, `Strong::try_from_box_with` rewrite: performance (owner approval of 2026-12-07)

Status: **unverified draft.** The product change is applied and measured; the
Kani, Verus, Miri, byte-check and certificate runs for it have not been done.

**Change.** `control_from_value` (`src/shared/convert.rs`) keeps its first
condition (`result.addr() == base.addr()`). In place of
`ptr::eq(result.with_addr(original.addr()), original)` it compares every
representation word of `result` and `original` after the first, read as
`usize`. The word count is `size_of::<*mut Control<..>>().checked_div(size_of::<usize>())`
(a checked division, for `clippy::arithmetic_side_effects`); `None` returns
`Error::Layout`. Under Kani the `with_addr` round trip does not keep the
address (the pointer keeps the new allocation's object), so the old check is
always false there. Changing `ptr::eq` to an address model, or CBMC
`--object-bits` 8 or 32, did not change that.

**Benchmark.** `tools/throughput-analysis/src/bin/from_box.rs`. Every timed call
creates the std `Box` (same method on both sides), converts it and drops the
owner. std: `Rc`/`Arc::from(Box)`; jzap: `try_from_box_in(Box::from_std(b))`,
and `try_from_box_with` into a local or concurrent budget.

Reproduction (base = `git archive ed597df` with the same bench file):

```bash
python3 tools/throughput-analysis/compare.py --binary base=<base from_box> --binary cand=<candidate from_box> --small-tasks "" --output target/verification/strong-from-box/time
```

Seeds 617, 6203 and 96011, one pinned CPU, rotated order, 420 accepted
intervals, each at least 1.13 s. The CI is a 95% t-interval over the three
per-seed ratios. The timing binary rebuilt with the checked division is
byte-identical to the measured candidate binary.

| Task (unmetered) | std ns (base bin / cand bin) | base ns | cand ns | cand/base (95% CI) | base/std | cand/std |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rc `u64` | 13.69 / 14.33 | 19.83 | 20.42 | 1.030 (0.84–1.22) | 1.449 | 1.425 |
| Rc `[u64; 8]` | 21.28 / 21.51 | 18.42 | 18.51 | 1.005 (0.97–1.04) | 0.866 | 0.861 |
| Rc `[u64]` len 1 | 24.59 / 25.54 | 23.44 | 21.88 | 0.933 (0.79–1.08) | 0.953 | 0.857 |
| Rc `[u64]` len 8 | 23.40 / 25.30 | 20.84 | 20.46 | 0.982 (0.90–1.06) | 0.891 | 0.809 |
| Rc `[u64]` len 64 | 27.35 / 28.81 | 26.84 | 28.20 | 1.051 (0.73–1.37) | 0.981 | 0.979 |
| Rc `str` | 24.99 / 26.90 | 24.19 | 26.40 | 1.091 (0.53–1.67) | 0.968 | 0.981 |
| Rc `dyn Any` | 21.83 / 26.00 | 19.91 | 19.87 | 0.998 (0.91–1.09) | 0.912 | 0.764 |
| Arc `u64` | 21.57 / 21.18 | 23.73 | 25.54 | 1.076 (0.93–1.23) | 1.100 | 1.205 |
| Arc `[u64; 8]` | 26.42 / 25.95 | 25.79 | 26.43 | 1.025 (0.92–1.14) | 0.976 | 1.018 |
| Arc `[u64]` len 1 | 28.18 / 26.48 | 26.52 | 26.30 | 0.992 (0.96–1.02) | 0.941 | 0.993 |
| Arc `[u64]` len 8 | 29.30 / 28.15 | 27.79 | 27.82 | 1.001 (0.90–1.10) | 0.948 | 0.988 |
| Arc `[u64]` len 64 | 36.25 / 38.18 | 35.07 | 33.92 | 0.967 (0.957–0.977) | 0.967 | 0.888 |
| Arc `str` | 30.87 / 28.62 | 28.68 | 29.51 | 1.029 (0.91–1.15) | 0.929 | 1.031 |
| Arc `dyn Any + Send + Sync` | 30.66 / 28.69 | 29.08 | 31.42 | 1.081 (0.95–1.20) | 0.948 | 1.095 |

- Candidate vs base: only Arc `[u64]` len 64 has a CI that excludes 1, and the
  candidate is faster there. The same std code measured in the two binaries
  differs by up to about 15% (Rc `dyn` 21.8 vs 26.0 ns).
- Budget rows (optional budget's total cost, not a std verdict): Rc local
  20.5–29.1 ns base, 19.8–26.8 ns candidate; Arc concurrent 38.4–46.2 ns base,
  38.97–45.7 ns candidate; no CI excludes 1.
- Above +15% vs std: Rc `u64` (base 1.449, candidate 1.425) and Arc `u64`
  (candidate 1.205, base 1.100). In the std loop LLVM removes the `Box<u64>`
  allocation and free; the jzap loop keeps that malloc and free in both builds.
  Why LLVM removes it only on the std side was not determined. This gap exists
  before the change.

**Memory** (`shared-memory` build, seed 617, 64 cases per task): base and
candidate CSVs are byte-identical. Unmetered: the same allocation calls and the
same held and peak requested bytes as std. Budgeted: +8 requested bytes (the
policy handle in the control block).

**Assembly** (v0-mangled release builds): base keeps the old check as a
constant-true `mov $1,%al; test %al,%al; je` and a cold `Error::Layout` path;
the candidate folds the metadata-word loop away for every shape. Allocation and
free calls and payload copies are the same. Epoch-loop instructions: Word JRc
104→96, Array JRc 123→117, Slice JRc 139→124, Text JArc 135→113, DynLocal JRc
131→128, DynShared JArc 146→127.

**Checks run:** `cargo test` default (451 passed) and `--all-features` (463
passed) on the candidate before the checked division; `cargo fmt --check` and
`cargo clippy --lib -D warnings` (default and all features) after it. Not run:
Miri, Kani, Verus, the byte check of the five benchmark binaries, the
certificate.

#### Step 6, the u64 from-box gap (owner decision of 2026-12-08)

The `u64` rows of the benchmark above stay above +15% against std (Rc 1.425,
Arc 1.205 with the candidate). The owner decided to keep the gap and record it.
Neither the benchmark nor the product changes for it.

**Cause** (LLVM IR and inlining remarks of the release benchmark build, under
the ignored `target/verification/strong-from-box/u64/`):

- On refusal, jzap returns the input `Box` in `Rejected`. The benchmark
  caller's `.ok().unwrap()` drops that `Result` in an out-of-line
  `drop_in_place`. The remark in the cold block is "too costly to inline
  (cost=75, threshold=0)".
- The box pointer then escapes, so LLVM keeps the box's `__rust_alloc` /
  `__rust_dealloc` pair: 2 allocation calls and 1 free per converted value,
  against std's 1 and 0.
- std's `Rc`/`Arc::from(Box)` never hands the box back (an allocation failure
  goes to `handle_alloc_error`), so LLVM removes the pair there.

**Ruled out:** `control_from_value`, the release path, the budget and
`Box::from_std`.

**Confirming build** (not timed): only the benchmark caller changed, to
`.unwrap_or_else(|_| unreachable!())`. The pair was removed in all 6 jzap `u64`
variants (1 allocation, 0 frees per call, as std).

**Decision.** No product change keeps the refusal contract and removes the
pair. The gap is recorded as the cost of returning the input on refusal: one
malloc/free pair, about 6 ns per call, for any caller that consumes the
refusal.

#### Step 6, `Strong::try_from_box_with` harnessed (owner approval of 2026-12-08)

The owner approved verifying the product change of the previous subsection
(`control_from_value`'s metadata-word check, `src/shared/convert.rs`, committed
in `c3d59a2`). With it, Kani reaches the success branch of
`Strong::try_from_box_with`, and the site is now a harnessed group site. No
other product file changed: the only other file under `src/` that changed is
the cfg(kani) proof file `src/boxed/charge_proofs.rs`.

**Harnesses** (`boxed::charge_proofs`, each `#[kani::unwind(5)]`, run with the
loop contracts). The helper `from_box_with` takes a Box charged on one ledger
and converts it with the shared policy `Budget::Limited` over a second ledger.
It checks:

- before: the Box's charge is exactly its allocation layout (`charged`);
- converted: the Box ledger is back at its start (the release in
  `try_from_box_with`), and the shared ledger holds exactly
  `allocation_layout::<C, P>(Layout::for_value(..))`, the control layout; after
  the owner is dropped, the shared ledger is back at its start;
- refused: the returned Box keeps its charge (`charged`), and the shared ledger
  is unchanged.

| Harness | Instantiation | Result |
| --- | --- | --- |
| `strong_rc_try_from_box_with_fixed` | `Rc<u64>`; Box ledger fixed (4096, 0); shared ledger limit 4096 (converted) and 0 (refused) | 0 of 766 failed, 2 of 2 covers satisfied |
| `strong_rc_slice_try_from_box_with_fixed` | `Rc<[u64]>` of length 1, the same ledgers | 0 of 785 failed, 2 of 2 covers |
| `strong_arc_try_from_box_with_fixed` | `Arc<u64>`, the same ledgers | 0 of 820 failed, 2 of 2 covers |
| `strong_try_from_box_with_local` | `Rc<u64>`; the Box ledger and the shared ledger each an arbitrary local ledger (`local()`) | 0 of 766 failed, 2 of 2 covers |

No `kani::assume` and no stub. `Arc` uses the same `Budget::Limited` policy; a
concurrent ledger was not tried. A first form with all six conversions in one
harness ran CBMC out of memory and was split into the three fixed harnesses.

**Closure entry.** `scripts/charge_closure.py`: `STRONG_FROM_BOX` lists the four
harnesses; the site
`('Box', 'extract', 'src/shared/convert.rs', 'Strong', 'try_from_box_with', ..)`
is `h(*STRONG_FROM_BOX)` (it was `open`); `INSTANTIATIONS` describes each
harness.

**Pins.**

| Pin | Old | New |
| --- | --- | --- |
| `charge_closure.PIN_HARNESSES` | (none) | 7 items added: `from_box_with`, `from_box_fixed`, `from_box_slice_fixed` and the 4 harnesses; no existing item changed |
| `charge_closure.PIN_BODIES` | (none; the site was `open`) | `src/shared/convert.rs\|Strong\|try_from_box_with`: `0d1b9557…0404647` (the body is unchanged since before `c3d59a2`) |
| `shared_bindings.PHASES`, `control_from_value` body (compacted text, sha256) | `d95b88bd6eaa1c0f…` (`ptr::eq` check) | `bfc3d7d5a7b510ad…` (metadata-word check) |
| `shared_bindings.check`, shared unsafe blocks | 98 | 99 |
| `check_unsafe_inventory.py`: group `G15`, all blocks, shared bindings | 98, 607, 186 | 99, 608, 187 |

The extra block is the word read `unsafe { new.add(i).read() != old.add(i).read() }`.
The existing routing rule binds it to `shared_value_caller` (with
`shared_pointer_frame` also listed). `verify_deque.py` and
`verify_owner_protocol.py` hash the source tree per run; they have no pinned
value that changed.

**Controls.**

| Control | Mechanism | Result |
| --- | --- | --- |
| `strong-from-box-release-changed` (the release names `Accounting::Unmetered`) | `charge_closure.py --controls` | refused: pinned function body changed |
| `strong-from-box-release-other-bytes` (the release of `Layout::new::<()>()`) | Kani, `verify_budget_native.py --mutations`, on `strong_rc_try_from_box_with_fixed` | detected: `assertion failed: committed(ledger) == base` |
| `strong-from-box-release-other-policy` (the release against `Accounting::Unmetered`) | the same | detected: `assertion failed: committed(ledger) == base` |

The bytes control first used `Layout::new::<u8>()`. That run failed: Kani's
dealloc layout check (`rust_dealloc must be called on an object whose
allocated size matches its layout`) stopped the path before the ledger
assertion, so the runner's check that the failure is a ledger assertion
refused it. A zero-byte layout skips the dealloc call in
`storage::deallocate` and still releases a different byte count. The whole
`verify_budget_native.py --mutations` run was then repeated; that run is the
one reported.

**Byte check** against `72c1872`: all five executables byte-identical (691,
834, 706, 645 and 573 functions, 0 different). None of the five contains
`try_from_box_with` or `control_from_value`, so no function inlines them. This
check does not cover the changed function's own machine code; that was
compared in the previous subsection's benchmark build.

**Earlier vacuous harness.** In a disposable copy with covers added,
`shared::proofs::actual_box_slice_transfer_preserves_metadata_and_new_provenance`
now reaches its assertions: "box built", "converted" and "assertions reached"
satisfied; "box refused" and "conversion refused" unreachable; 0 of 698
checks failed. The harness itself was not changed.

**Checks** (fresh on the final tree, one at a time):

| Check | Result | Time |
| --- | --- | ---: |
| byte check against `72c1872` | 5 of 5 byte-identical; 0 different functions | 34 s |
| `python3 scripts/charge_closure.py --controls` | pass; 20 scanner, 5 group closure and 4 trust row controls refused; group statically closed | 20 s |
| `python3 scripts/verify_budget_native.py --mutations` | exit 0; 92 harnesses (87 with the loop contracts, 4 std, 1 unrolled), every cover satisfied; 19 Kani controls detected, 5 plan controls refused | 32 min 14 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | exit 0, pass, `source_closure_complete` true; 64 of 64 mutations detected | 21 min 57 s |
| `python3 scripts/verify_deque.py --kani --mutations` | exit 0, pass, complete; 9 harnesses, 11 controls | 9 min 13 s |
| `bash scripts/verify.sh --area shared --check models --check kani` | PASS: `verify_shared.py` (187 shared bindings); Kani 20 of 20 `shared::proofs` and 2 of 2 `budget::concurrent::proofs` harnesses | 1 min 51 s |
| `verify.sh --area shared --check miri` / `miri-tree` / `miri-32` | each 59 passed (5 + 10 + 44), 0 failed | 23 s / 16 s / 23 s |
| `python3 scripts/check_unsafe_inventory.py` | OK, 608 blocks | 2 s |
| `cargo fmt --all --check` | OK | under 1 s |
| `cargo clippy --lib -D warnings` (default; `--all-features`) | OK; OK | 4 s; 2 s |
| `cargo test --locked --offline` (default; `--all-features`) | 451 and 463 passed, 0 failed | 86 s; 73 s |
| `python3 scripts/test_verify.py` | 98 tests OK | 2 min 48 s |
| `bash scripts/verify.sh` (quick) | PASS (runner, format, tests, clippy all features and core) | 3 min 17 s |
| `bash scripts/verify.sh --check docs` | PASS (run after the last edit of this section) | under 1 min |
| certificate counts | below | 6 s |

`scripts/source_certificate.py` (the full campaign) was not run: it reruns
every area and the four link profiles, and its last local campaign stopped at
an environment failure of the mutation copies (see "Certificate" in "Ledger proof
with real ghost parameters"). The counts below are the local recount used in the earlier
steps: the fresh `budget-native`, `owner-protocol`, `vec-deque` and `shared`
summaries of this step, the other area summaries and the direct-Verus summary
reused (their sources did not change).

**Group status.** Closed: every site of every group member is `harness` or
`trust`, and `Buffer` is closed.

| Before | After |
| --- | --- |
| `Strong::try_from_box_with` (`open`) | none |

**Counts** (certificate obligations):

| Disposition | Before (step 6, unrolled exchange) | After |
| --- | ---: | ---: |
| `trust-boundary` | 5 | 5 |
| `pinned-ownership-induction` | 42 | 42 |
| `pinned-ownership-induction+trust` | 0 | 62 |
| `premise-stated-not-proved` | 915 | 854 |
| total | 1,196 | 1,197 |

62 rows moved from stated to `pinned-ownership-induction+trust`, the same 62 as
the earlier what-if. The total grew by one: the new word-read block is a
shared binding row (`shared_value_caller` in `control_from_value`), and it is
stated. The stated count is therefore 854, not the 853 of the what-if. The one
Box/Vec credit row still stated is `Box::from_raw` (`src/boxed/owned.rs`),
which awaits an owner decision.

#### Step 6, `Box::from_raw` bound as `instantiated-kani+trust` (owner approval of 2026-12-08)

The owner approved a mixed basis for the one Box/Vec credit row that was still
stated: the `transferred_credit` row of `Box::from_raw`
(`src/boxed/owned.rs:137`, the call `Self::from_raw_parts(.., Unmetered)`). Its
premise has two parts, and neither basis alone covers both:

| Part of the premise | Who guarantees it | Evidence |
| --- | --- | --- |
| The adopted storage has no budget charge | the caller of the `pub unsafe fn` | the `# Safety` clause "without a budget charge" (`charge_closure.TRUST_DOCS`, trust item `public-unsafe-caller`) |
| The new policy `Unmetered` names no ledger | the library (its own literal) | the pinned `impl AllocationPolicy for Unmetered` and the actual-Rust Kani harness `budget::owned::proofs::budget_and_unmetered_name_one_ledger_on_every_call` (`scripts/policy_spec.py`, `SIMPLE[('Unmetered', 'budget')]`) |

**Rule.** `premise_status.KANI_TRUST_ROWS` lists the row. It is reported as
`instantiated-kani+trust`. This row-level rule is separate from rule C of
`scripts/local_acceptance.py`, which is contract-level and admits the item
`core-semantics` only. `kani_trust_row` grants the basis only while:

- the function's `# Safety` clause is marked stated on the source
  (`trust-doc:src/boxed/owned.rs|from_raw`);
- every policy determinism harness of `scripts/policy_spec.py` and its
  body-mutation control are in the verified set.

`check_kani_trust_rows` (called by `check_trusted`) refuses an entry unless its
item is `public-unsafe-caller` with a `TRUST_DOCS` clause, its function is a
`pub unsafe fn` with exactly the pinned text, its contracts are credit
contracts, and its Kani fact is a pinned simple policy of `policy_spec.SIMPLE`.
A row cannot be in both `TRUST_BOUNDARY_ROWS` and `KANI_TRUST_ROWS`.

No file under `src/` changed. No new harness was written and no Kani run was
needed: the harness and the pins already existed. There is no body-mutation
control for `Unmetered::budget` itself; its body is held by the text pin of
`policy_spec.py`.

**Controls** (`charge_closure.py --controls`, `trust_row_controls`; 7 now):

| Control | Change | Result |
| --- | --- | --- |
| `kani-trust-row-without-harness` | the `Unmetered` harness removed from the verified set | stated |
| `kani-trust-row-without-control` | the policy body-mutation control removed from the verified set | stated |
| `kani-trust-row-without-clause` | on a copy, "without a budget charge" removed from the `# Safety` section | stated |
| `trust-row-unlisted-function` (existing) | `from_raw` with the clause only | not `trust-boundary` |

**Checks** (2026-12-08, this tree):

| Check | Result |
| --- | --- |
| `python3 scripts/charge_closure.py --controls` | pass; 20 scanner, 5 group closure and 7 trust row controls refused |
| `python3 scripts/test_verify.py` | 98 tests OK |
| `bash scripts/verify.sh --check docs` | PASS |
| certificate counts (the local recount of the previous subsection, same summaries) | below |

`scripts/source_certificate.py` was not run, for the reason given in the
previous subsection.

**Counts** (certificate obligations):

| Disposition | Before | After |
| --- | ---: | ---: |
| `instantiated-kani+trust` | 14 | 15 |
| `trust-boundary` | 5 | 5 |
| `pinned-ownership-induction` | 42 | 42 |
| `pinned-ownership-induction+trust` | 62 | 62 |
| `premise-stated-not-proved` | 854 | 853 |
| total | 1,197 | 1,197 |

No Box/Vec credit row is stated now.

## Vec and Box local premises (2026-12-08)

One of five parallel sessions on the stated rows; branch
`claude/i16-vec-box-local`, started from `336ef86`. Scope: the stated rows
whose site is under `src/vec.rs`, `src/vec/` and `src/boxed/` and whose
contract is not a credit contract (the charge group is closed above). Only
bases already approved are used; no rule was widened and no trust item added.
No product file changed: `git diff 336ef86 -- src ':!src/**/*proofs.rs'` is
empty, so no machine-code comparison was needed. The one file under `src/`
that changed is the proof module `src/vec/growth_proofs.rs` (`cfg(kani)`).

### The rows

From the binding list of `scripts/verify_owner_protocol.py` (run in this
session), with the dispositions of `premise_status.disposition`: 176 rows of
the scope were `premise-stated-not-proved`, 148 under `src/vec*` and 28 under
`src/boxed/`. By the premise each needs:

| Group | Rows | Premise |
| --- | ---: | --- |
| Vec invariant in an inexact text | 27 | `len<=cap` with the byte bound, or `len<=cap<=limit` without it, or the exact text with one row outside `Vec<T, P, L>` |
| Vec capacity paths | 11 | the invariant and two local facts of the capacity handed to `resize_storage`; the words handed to `grow_for_push` |
| Literal of the public unsafe `Vec::from_raw_parts` | 6 | the three words and the layout, promised by the caller |
| `Buffer::append` | 2 | the Buffer invariant, stated with a limit that a Buffer does not have |
| Vec iterator | 8 | `0..len` inside the capacity at `Vec::into_iter`; the pair invariant of `vec::IntoIter` in its methods |
| Two Vec owners | 9 | the Vec invariant of two owners (`append_owner`, `exchanged_owners`) |
| Vec invariant and `call_requires` | 23 | `initialized_operation` (4), `complete_splice` (4), `retained_loop` (6), `dedup_loop` (9) |
| Rows bound to a Kani harness | 16 | `kani:suffix_guard_...` (10), `kani:within_capacity_push_...` (4), `kani:staging_push_...` (2) |
| `Vec<u8>` only | 9 | `vectored_owner` (6), `extend_operation` (3) |
| Guard and cursor states | 34 | the Drain and Splice hole states (14), `Compact` and `ExtractIf` (7), the cursors of `Drain` (4), of the Box slice iterator (8) and of `stage_batch` (1) |
| Box allocation extents | 22 | `boxed_to_owner`: the layout of a Box allocation and of a boxed slice |
| Others | 9 | `adopted_owner` (6), `buffer_span` (2), `prefix_storage_connection` (1) |

### What moved

53 rows, under four bases.

**`instantiated-kani`, owner Vec (29 rows).** The maintained `requires` is
restated as exactly the Vec invariant, as step E of unit 4 did for eight
contracts. A restatement only strengthens the premise of a maintained
function; its conclusion and its body are unchanged and it is verified again.

| Contract | Rows | Functions | Restatement |
| --- | ---: | --- | --- |
| `checked_index_before_access` | 6 | `as_slice`, `as_mut_slice`, `Drop::drop`, `try_push_mut`, `try_insert_mut`, `leak` | `len<=cap` to `len<=cap<=limit` (a `limit` parameter the conclusion does not use) |
| `removal_before_moves` | 2 | `remove` | the same |
| `swap_remove_before_moves` | 2 | `swap_remove` | the same |
| `spare_view_before_slice` | 2 | `spare_capacity_mut`, `split_at_spare_mut` | the same |
| `owned_resize_in_owner` | 5 | `try_resize_owned` | new; requires the invariant and calls `owned_resize_operation` (`len<=cap<=limit`) |
| `clone_within_owner` | 4 | `try_extend_from_within` | new; calls `clone_within_operation` |
| `owner_bulk_commit` | 5 | `try_extend_copy`, `try_extend_cloned` | new; `owner_valid(s,size)`, calls `commit_reserved_owner` |
| `owned_iterator_constructor` | 3 | `into_iter` (the length store and the two literal fields) | new; calls `cursor_before_read(0, len, cap, ..)` in both directions |

The two numeric models of `panic-state.verus.rs` are composed without
`byte_valid`, so their rows are bound to wrappers in
`wrapping-memory.verus.rs` that state the whole invariant. Two contracts had
one row outside `Vec<T, P, L>` and are split instead of relaxing the row
check:

- `checked_index_before_access` had the `storage::deallocate` block of the
  local guard `Allocation` inside `Drop for Vec`. That row is now bound to
  `owner_storage_release` (the same `requires` as before) and stays stated.
- `commit_reserved_owner` keeps the dispatch row of `src/clone.rs`, stated;
  the five Vec rows are bound to `owner_bulk_commit`.

**`instantiated-kani`, owner Buffer (2 rows).** `Buffer::append` was bound to
`reservation_before_bulk_write`, which requires `len<=cap<=limit`; a Buffer has
no limit. The rows are bound to the new `buffer_append` (`len<=cap,
byte_valid(cap,size)`, the Buffer invariant; it calls `buffer_reserve` and
proves the span the copy writes). Buffer is closed and `append` has its
closure harness (unit 1, step 4).

**`instantiated-kani`, pair owner `IntoIter` (5 rows).** The methods of the
Vec iterator (`as_slice`, `as_mut_slice`, `next`, `next_back`, `Drop::drop`)
need `front <= back <= cap` with the byte bound of the capacity. This is the
pair invariant `closure_iter_invariant` that the fixture `closure_iter` has
assumed since step 7 of unit 1 without a closure of its own (step 9, "Not
decided by the script"). `scripts/owner_closure.py` now closes it as a pair
owner (`PAIRS`, `pair_sites`, `pair_report`):

- the struct is exactly `owner: Vec<T, P, L>, span: crate::span::Span`, both
  private, in `src/vec/ownership.rs`, which has no child file and includes
  only a proof file, so only that file can name the fields;
- every literal of the struct (scanner inventory) and every use of a field in
  the file (`x.owner...`, `x.span...`, `mem::swap|replace|take`) is a site
  with an entry; a site without an entry, an entry without a site, a literal
  or pattern outside the inventory and a field of an unnamed receiver fail the
  script;
- 4 sites are mapped to harnesses of the `owner-metadata` group that assert
  the pair invariant and the Vec invariant on every exit, each admissible by
  the rules of step 9 (owner or iterator from a pinned helper, no other
  assumption; a harness that builds an `IntoIter` literal itself is now
  refused): the literal in `Vec::into_iter`
  (`closure_into_iter_preserves_the_invariant`), `self.span.next()` and
  `self.span.next_back()` (`closure_iter_steps_preserve_the_pair_invariant`),
  and `mem::swap(self, &mut replacement)` in `try_clone_from`
  (`closure_iter_clone_from_...` and `closure_whole_value_exchange_...`);
- the other 19 uses are pinned reads: `self.span.front()` and
  `self.span.len()` (the two getters are pinned as `&self` functions of
  `src/span.rs`), `self.owner.ptr.as_ptr()`, `self.owner.policy.try_clone()`
  and `self.owner.limit`;
- the pair owner is closed only while Vec is closed.

The rows are bound to the new contract `owned_iterator_cursor` (the `requires`
of `cursor_before_read`, which it calls); `premise_status.OWNER_INVARIANT` has
the owner `IntoIter` with that text and the file `src/vec/ownership.rs`. The
instantiation is `T = ()` for every site, as for Vec. The rows of the Box
slice iterator and of `Drain` stay on `cursor_before_read`, stated.

**`instantiated-kani+local`, rule A (11 rows).** `scripts/local_acceptance.py`
has a Vec area (owner Vec, no wrapper):

| Contract | Rows | Split of the `requires` | Discharge |
| --- | ---: | --- | --- |
| `resized_owner` | 5: the call in `grow_to` and in `try_shrink_to`, the `reallocate` block and the two stores of `resize_storage` | (i) `owner_valid(s,size)`; local `s.len<=capacity<=s.limit` and `byte_valid(capacity,size)` | Kani: `closure_resize_callers_establish_the_local_facts` runs `grow`, `reserve_length`, `try_reserve`, `try_reserve_exact` and `try_shrink_to` with `Vec::resize_storage` replaced by a stub asserting `len <= cap <= limit` and `layout::array::<T>(cap).is_ok()` |
| `push_growth_caller` (new) | 6: the `grow_for_push` block and the two stores of `try_push`, the `reallocate` block and the two stores of `grow_for_push` | every conjunct local: `len<=cap<=limit`, `byte_valid(cap,size)` | Kani: `closure_push_establishes_the_local_facts` runs `try_push` with `grow_for_push` replaced by a stub asserting the same of the words it receives |

`push_growth_caller` models the growth of a full owner's push from the words
`try_push` passes (it calls `reserve_owner`, which calls the product kernels);
the six rows were bound to `resized_owner`, whose local facts hold in
`grow_for_push` only after its own checks. The harnesses are in
`vec::growth_proofs::sized::local` and run from the pinned fixtures
`closure_owner` (`T = ()`) and `closure_sized_owner` (`u8`, `u64`,
`[u64; 200]`, a 64-aligned type), under `LengthLimit` of any word and
`Unlimited`. A stub refuses after its assertions, so no storage is touched; a
sized fixture owns no storage, so the push harness runs `try_push` only when
`len >= cap`, which is every execution that reaches the callee (stated here
because the script does not detect such a branch). The byte bound is vacuous
at `T = ()` and asserted at the four sized types.

`local_acceptance.check_vec` pins the product call table of the stubbed
callees over every non-proof file of the module `vec` (`resize_storage` from
`grow_to` and `try_shrink_to`, `grow_to` from `grow` and `reserve_length`,
`grow_for_push` from `try_push`), requires the harness to enter each callee
through every function that calls it, and `check_kani` now compares the whole
list of stub attributes of a harness (the row callee, then exactly the listed
storage stub `deallocate`). A contract whose conjuncts are all local facts
with Kani discharges must list exactly its conjuncts.

**`trust-boundary` (6 rows).** `raw_parts_owner` binds the six fields of the
literal in the public unsafe `Vec::from_raw_parts`. Its `# Safety` section
states the premise ("valid array layout, len <= capacity <= limit"), which is
the caller's obligation by the owner's rule restated on 2026-12-01; the item
`public-unsafe-caller` names the function. Step 9 of unit 1 left it stated
because library code also calls the function. Each such call is a site of the
Vec closure with its own disposition since then, and the charge row of the
same literal is already `trust-boundary`. The contract is bound as
`string_raw_parts_caller` was: the `requires` is the one conjunct
`vec_raw_parts_contract(len,cap,limit,size)` with a pinned spec, the function
has its pinned public unsafe signature, every row is in it, and in addition
the `# Safety` section must state the clause and Vec must be closed
(`TRUST_TEXT`, `safety_section`, `check_instantiated`, `disposition`).

### Left stated

123 rows. Three groups are stopped on a question for the owner (below); the
others have no approved basis that applies as defined, or were not attempted.

| Contract | Rows | Why |
| --- | ---: | --- |
| `append_owner`, `exchanged_owners` | 9 | the `requires` is the Vec invariant of two owners; rule A admits the invariant at most once and `check_instantiated` compares one text (decision 1) |
| `initialized_operation`, `complete_splice` | 8 | the Vec invariant and `call_requires`; step E of unit 4 left these for an owner decision (decision 2) |
| `retained_loop`, `dedup_loop` | 15 | `len<=cap` with the byte bound and `call_requires`: the same decision after a restatement; the 2 `dedup_loop` rows of `compact_one` (`src/vec/compaction_driver.rs`) are not in `Vec<T, P, L>` and would stay stated |
| `kani:suffix_guard_restores_every_admitted_original_length` | 10 | the contract is a Kani harness with its own assumption, not a maintained `requires` (decision 3); 2 rows are in `Vec<u8, ..>::try_write_fmt` and would stay stated |
| `kani:within_capacity_push_preserves_every_numeric_owner` | 4 | the same (decision 3) |
| `kani:staging_push_preserves_every_admitted_word_owner` | 2 | the harness assumes the premise of the staging owner; the rows are in the free function `stage_push` |
| `vectored_owner`, `extend_operation` | 9 | rows in `Vec<u8, ..>` and its `Writer`; the whole-method closure exists only at `T = ()` (rule E is on hold, unit 9) |
| `cursor_before_read`, `Drain` | 4 | needs the Drain's unread range inside the capacity; `closure_drain_invariant` does not state it and Drain is not a closed pair owner |
| `cursor_before_read`, Box slice iterator | 8 | an owner of its own (`ptr`, `span`, `layout`) in `src/boxed/slice.rs` without a closure harness; not attempted |
| `cursor_before_read`, `stage_batch` | 1 | the `fill` block of the staging owner in a free function |
| `hole_restore`, `hole_move`, `splice_operation`, `stage_operation`, `splice_fill_loop` | 14 | `hole_valid`: the state of a Drain or Splice with its owner, which is not an owner of the closure (three also have `call_requires`); not attempted |
| `compaction_before_move`, `extraction_before_move`, `extract_next_loop` | 7 | the `Compact` and `ExtractIf` guard states with `original <= cap` or `total <= cap`: pair invariants that are not closed; not attempted |
| `boxed_to_owner` | 22 | `len<=limit, byte_valid(len,size)`: 16 rows are unsafe blocks of Box functions, whose premise is the layout of the Box allocation (Box has a charge closure and no layout closure); 6 rows are the literal of `Vec::from_boxed_slice`, whose byte bound is the layout of the consumed `Box<[T]>` |
| `adopted_owner` | 6 | `source_len<=source_cap` is the `std` adoption item, but the `requires` also has the ledger invariant; no approved basis combines the two (rule C admits `core-semantics` only) |
| `buffer_span` | 2 | the Buffer invariant, the local fact `count<=cap-initial` and `call_requires`; rule A has no conjunct kind for `call_requires` |
| `prefix_storage_connection` | 1 | `IntoIter::try_clone_in`: a premise of the fresh copy and `call_requires`; the contract also binds rows of `src/init*` and `src/clone.rs` outside this unit |
| `owner_storage_release` | 1 | the release in the local guard `Allocation` of `Drop for Vec`, split from `checked_index_before_access` |

### Decisions for the owner

Each is one question; none changes product code.

1. *Two owners.* May `instantiated-kani` accept a contract whose maintained
   `requires` is the Vec invariant of two owners
   (`owner_valid(a,size),owner_valid(b,size)`)? It would change
   `premise_status.check_instantiated` (the invariant text once per listed
   owner word, every row still in `Vec<T, P, L>`); the append and exchange
   closure harnesses already take both owners from the fixture. 9 rows.
2. *`call_requires` beside the Vec invariant.* The rule text has "exactly the
   owner invariant (plus `call_requires`)" and `buffer_collect` has that form,
   but step E of unit 4 recorded "not moved without an owner decision" for the
   Vec contracts. If yes: `initialized_operation` and `complete_splice` move as
   they are; `retained_loop` and `dedup_loop` are restated to the whole
   invariant first and the two driver rows are split off. 21 rows.
3. *A Kani harness as the contract.* May a row bound to a `kani:` contract be
   `instantiated-kani` when `owner_closure.admissible` accepts that harness
   (owner from a pinned fixture helper, no other assumption, registered in a
   certificate group) and the row is in `Vec<T, P, L>`? It would add that
   acceptance path to `premise_status.py`, and the two harnesses of
   `src/vec/cursor_proofs.rs` would take their owner from `closure_owner`
   (the suffix guard for every `original`). 12 rows.

### Pins and controls

| Assignment | Granted by | Pins | Controls (each refused or detected) |
| --- | --- | --- | --- |
| the eight restated Vec contracts and `buffer_append` | `premise_status.check_instantiated` | the exact `requires` text of each maintained function; the row check (file of the owner, `Vec<T,`/`Buffer<T,`) | unit tests: per contract the earlier weaker text, the text without the byte bound and a stronger text are refused; a row in the guard `Allocation`, in `src/clone.rs`, in `Vec<u8, ..>`, in `IntoIter` or in another file is refused; each contract fails when its owner is not closed |
| `owned_iterator_cursor` | `check_instantiated` with the owner `IntoIter` of `owner_closure.pair_report` | the struct fields, the two getter signatures, the pair invariant and the helper (`PAIR_INVARIANTS`, `HELPERS`), the table of 23 sites | `owner_closure.py --controls`, 9 new: Vec not closed; an assumption added to the steps harness; an unmapped `span.clear()`; a store to `self.span`; a lend `&mut self.owner`; a second literal; a destructuring pattern; a third field; a getter taking `&mut self`. Unit tests: a transition mapped as a read, an unregistered harness, a stale entry and a harness without a fixture owner. Kani (`owner-metadata`), 2 new: the literal built with `Span::full(usize::MAX)`, `Span::next_back` storing `usize::MAX` |
| `resized_owner`, `push_growth_caller` | `local_acceptance.check` (rule A) | the split of each `requires`, the stub bodies, the stub attribute lists, the harness entry calls, the product call table | unit tests: an added conjunct, a removed local fact, the invariant removed, a contract out of the verified set, a harness out of its group, each stub assertion weakened or removed, a stub attribute removed or added, a caller no longer run, an added assumption, a new product call of `resize_storage`, `grow_to` or `grow_for_push`, an entry function not run, a row outside the pinned functions, Vec not closed. Kani (`vec-layout-growth`), 4 new: `try_shrink_to` below the length, `grow` above the limit, `grow_to` without the element size, `try_push` passing its words in the wrong order |
| `raw_parts_owner` | `premise_status.check_trusted`, and Vec closed in `check_instantiated` and `disposition` | the one conjunct, the spec text, the signature, the `# Safety` clause | unit tests: a second conjunct before or after the item, the item replaced by its expansion, a changed spec, the function made `pub(crate)`, the clause or the `# Safety` heading removed, a row in another function, file or impl, Vec not closed |

`FOUNDATION_CONTROLS` is 194 (188 and the six Kani controls).

### Run

On the final tree of this section, one at a time (Rust 1.95.0, Kani 0.68.0
with CBMC 6.11.0, Verus 0.2026.11.02, z3 4.16.0; a fresh container, 4 cores).

| Check | Result | Time |
| --- | --- | ---: |
| each new harness alone first (`cargo kani --exact -Z stubbing`, before the format pass) | both verified, 0 of 2,124 and 0 of 2,179 checks failed; every stub assertion reached with status SUCCESS in each instantiation; 10 of 10 cover properties satisfied in each | 51.8 s and 106.1 s (2 min 46 s with the build) |
| `python3 scripts/verify_source.py --group vec-layout-growth --group owner-metadata --mutations` | pass, inputs unchanged; `vec-layout-growth` 10, 7 (sized, stubbed) and 2 (the new stub harnesses) harnesses, `owner-metadata` 33 harnesses, all verified; 62 of 62 controls detected (23 and 39), the six new ones among them | 67 min 28 s |
| `python3 scripts/owner_closure.py --controls` | Buffer, Vec, VecDeque, Scratch, BinaryHeap, ScratchBuf and the pair owner IntoIter closed; 35 of 35 controls detected (26 and the 9 new) | 2 min 47 s |
| `python3 scripts/verify_owner_protocol.py --mutations` | pass, 65 results, the owner composition 621 verified and 0 errors, 64 mutation controls detected, `source_closure_complete`, no reused prerequisite; bindings 481 (91 state writes, 10 lends, 132 constructor fields, 180 unsafe callers) | 21 min 57 s |
| `python3 scripts/test_verify.py` | 103 tests OK (98 and the five of `VecLocalPremiseTests`) | 4 min 17 s |
| `bash scripts/verify.sh` (quick) | PASS: runner, format, tests (463 passed, 0 failed), clippy with all features and core | 4 min 41 s |
| `bash scripts/verify.sh --check docs` | PASS (run after the last edit of this section) | under 1 min |

A first run of `verify_source.py --group vec-layout-growth --mutations`
(41 min 53 s; its 19 harnesses verified and its 23 controls were detected)
ended with "Direct verification inputs changed during execution", because
scripts were edited while it ran. It is not counted; the run in the table is
the rerun, with no file edited during it.

Not run in this session: `scripts/source_certificate.py` (the full campaign);
the other foundation groups (`buffer`, `clone`, `vec-element-loops`,
`vec-compaction`, `vec-splice-fill`, `vec-extraction`, `deque-closure`,
`heap-closure`, `scratch-closure` and the rest), whose harnesses the closure of
Vec, VecDeque and Buffer rests on (their proof files and every product file
are unchanged since `336ef86`; their last recorded runs are in the sections
above); the area scripts of the other units; `scripts/verify_panic_paths.py`;
Miri; benchmarks.

### Row counts of the unit

Rows of the scope from the owner-protocol binding list of this session,
dispositions by `premise_status.disposition` with the closure report of this
tree (a local script, `target/verification/i16/vecbox/rows.py`). The verified
set is the maintained functions of the owner composition and the harnesses of
the owner step; the credit rows of the scope are not in the table (their
charge facts come from other stages). The certificate itself was not run, so
there is no recount of the 1,197 rows here.

| Disposition | Before (`336ef86`) | After |
| --- | ---: | ---: |
| `solver-and-source-connected` | 43 | 43 |
| `instantiated-kani` | 38 | 74 |
| `instantiated-kani+local` | 0 | 11 |
| `trust-boundary` | 0 | 6 |
| `premise-stated-not-proved` | 176 | 123 |
| total | 257 | 257 |

Of the 176, 148 were under `src/vec*` and 28 under `src/boxed/`; after, 97 and
26. The 53 moved rows are exactly the rows of the contracts in "What moved".
The binding counts that the certificate pins are unchanged (91 state writes,
10 lends, 132 constructor fields, 180 unsafe callers).

### The three decisions, applied on the merged tree (2026-12-08)

The questions above were answered in the coordinator's record: question 1 by
"`Allocation` as an owner, and contracts over two Vec owners (owner decisions
of 2026-12-08)", question 2 by "Vec and Box local premises: applied by
precedent (2026-12-08)" (the rule text and `buffer_collect`), question 3 by
"Rows bound to a Kani harness contract (owner decision of 2026-12-08)". The
same record accepts the `trust-boundary` binding of `raw_parts_owner` by the
precedent `string_raw_parts_caller`. The coordinator branch (`43ffd6a`, with
the merged units 4, 5 and 6) was merged into this branch first; the conflicts
kept both sides. Two keys of `premise_status.TRUST_TEXT` had the same name
with different meanings, so this unit's clause pin is now `safety_clause`
(unit 6 keeps `safety` for a whole section text). No product file changed;
under `src/` only the proof modules `src/vec/growth_proofs.rs` and
`src/vec/cursor_proofs.rs` differ from `336ef86` in this unit's files.

42 more rows are `instantiated-kani`, owner Vec, every row in `Vec<T, P, L>`.

| Decision | Contract | Rows | What was done |
| --- | --- | ---: | --- |
| 1, owner approval | `append_owner` | 3 | `words` is a list of two owner words; `expected_requires` writes the invariant text once per word (`owner_valid(destination,size),owner_valid(source,size)`) |
| 1 | `exchanged_owners` | 6 | the same (`a`, `b`); the six swap operands of `try_reuse_larger_buffer` |
| 2, by precedent | `initialized_operation` | 4 | `owner_valid(s,size)` and `call_requires` of `cb`, unchanged |
| 2 | `complete_splice` | 4 | `owner_valid(original,size)` and `call_requires` of `cb` and `alloc`, unchanged |
| 2 | `retained_in_owner` (new) | 6 | requires the whole invariant and `call_requires(cb,(i,))`; calls `retained_loop` |
| 2 | `dedup_in_owner` (new) | 7 | the same with `call_requires(cb,(i,j))`; calls `dedup_loop`. The 2 rows of `compact_one` stay on `dedup_loop`, stated |
| 3, owner approval | `kani:suffix_guard_restores_every_admitted_original_length` | 8 | the harness takes its owner from `closure_owner` and any `original`; it asserts `len == min(original, len)` |
| 3 | `kani:within_capacity_push_preserves_every_numeric_owner` | 4 | the harness takes its owner from `closure_owner`; its assertions are unchanged |

For decision 3, `premise_status.check_harness_contract` grants the basis to a
`kani:` contract only when the contract name is its harness, the harness is
in a group the certificate runs (`vec-cursors`), and
`owner_closure.admissible` accepts it as a writer harness whose fixture
helpers belong to Vec alone (`src/vec/cursor_proofs.rs` is now a proof file
of the Vec owner). The two `SuffixGuard` literal rows of
`Vec<u8, ..>::try_write_fmt` cannot stay on that contract (a row outside
`Vec<T, P, L>` refuses it), so they are bound to `extend_operation`, the
stated model of that function, beside its `Writer` rows. The decision's
record says they "stay stated"; the rebinding is how they do, and is reported
here because the record does not name it.

**Controls**, each refused (unit tests, `VecLocalPremiseTests`):

| Decision | Control |
| --- | --- |
| 1 | per contract: one of the two invariants weakened (either side), one missing, a third conjunct, the same owner stated twice in the text; a table entry with a repeated word, with three words or with none; a row in `BinaryHeap` or in `Vec<u8, ..>`; Vec not closed |
| 2 | per contract: the invariant weakened or removed, an added conjunct; a listed conjunct that is not a `call_requires` of a callback (three forms); a `dedup_in_owner` row in `compact_one`; Vec not closed |
| 3 | the owner from the earlier numeric fixture or from `from_raw_parts` (builds an owner), from `Vec::with_limit` (no fixture helper); an added `kani::assume` in each harness; a store to an owner word; the harness out of its group; the contract naming another harness; the fixture of another owner; a row in `Vec<u8, ..>::try_write_fmt`, in the free function `stage_push` or in `src/deque.rs`; Vec not closed |

The Kani controls `suffix-original-length` and `push-capacity-argument` of
`vec-cursors` already name the two harnesses and still must be detected
(run below).

**Run**, on the final merged tree, one after another with no file edited
during the sequence:

| Check | Result | Time |
| --- | --- | ---: |
| the two restated harnesses alone first | both verified (0 of 266 and 0 of 478 checks failed; the cover `original < initialized` satisfied) | under 1 min |
| `python3 scripts/verify_owner_protocol.py --mutations` | pass, 65 results, the owner composition 623 verified and 0 errors, 64 mutation controls detected, `source_closure_complete`, no reused prerequisite; bindings 481 (91 state writes, 10 lends, 132 constructor fields, 180 unsafe callers) | 22 min 1 s |
| `python3 scripts/verify_source.py --group vec-cursors --group vec-layout-growth --group owner-metadata --mutations` | pass, inputs unchanged; 4, 10 + 7 + 2 and 33 harnesses verified; 66 of 66 controls detected (4, 23 and 39) | 79 min 15 s |
| `python3 scripts/owner_closure.py --controls` | Vec, Buffer, VecDeque, Scratch, BinaryHeap, ScratchBuf and IntoIter closed; 35 of 35 controls detected | 3 min 0 s |
| `python3 scripts/test_verify.py` | 111 tests OK (the merged suite; eight in `VecLocalPremiseTests`) | 4 min 27 s |
| `bash scripts/verify.sh` (quick) | PASS: runner, format, tests (463 passed, 0 failed), clippy with all features and core | 4 min 48 s |
| `bash scripts/verify.sh --check docs` | PASS (run after the last edit of this section) | under 1 min |

Not run on the merged tree: `scripts/source_certificate.py`, the other
foundation groups and the area scripts of the other units (as listed under
"Run" above), `scripts/charge_closure.py --controls`,
`scripts/verify_panic_paths.py`, Miri, benchmarks.

**Row counts of the unit** (as above; the bindings of the owner-protocol run
of this table):

| Disposition | `336ef86` | Before the decisions (`a5dc6ff`) | Final |
| --- | ---: | ---: | ---: |
| `solver-and-source-connected` | 43 | 43 | 43 |
| `instantiated-kani` | 38 | 74 | 116 |
| `instantiated-kani+local` | 0 | 11 | 11 |
| `trust-boundary` | 0 | 6 | 6 |
| `premise-stated-not-proved` | 176 | 123 | 81 |
| total | 257 | 257 | 257 |

95 rows of the unit moved in all. The 81 left stated (55 under `src/vec*`, 26
under `src/boxed/`) are the rows of "Left stated" above without the three
decided groups: `boxed_to_owner` 22, `cursor_before_read` 13, the hole states
14, the `Compact` and `ExtractIf` states 7, `vectored_owner` 6,
`extend_operation` 5 (3 and the two rebound guard rows), `adopted_owner` 6,
`dedup_loop` 2, `kani:staging_push_...` 2, `buffer_span` 2,
`prefix_storage_connection` 1, `owner_storage_release` 1.

## Unit 6: Shared ownership (Rc, Arc, Weak)

Branch `claude/i16-shared`, started from `336ef86` on 2026-12-08. This section
is the design of the unit under the approved bases. Its result: the approved
bases, exactly as defined, close none of the 121 stated rows by an owner
closure. Two rows are exactly the promise of a public unsafe caller
(`trust-boundary`, below). No product file changed.

### The stated rows

From `shared_bindings.check()` on this tree (187 bindings): 137 rows are bound
to a stated shared contract, 121 of them under `src/shared.rs` and
`src/shared/` and 16 under `src/budget*` (`OwnedBudget`,
`OwnedConcurrentBudget`, `MemoryBudget::limit`). The 121 rows by the premise
each needs at its site:

| Group | Rows | Contracts (rows) | Premise at the site |
| --- | ---: | --- | --- |
| L: a handle that exists on entry | 44 | `shared_header_caller` 22, `shared_value_caller` 7, `shared_source_retirement` 5, `shared_release_caller` 3, `shared_payload_extent` 3, `shared_last_strong` 1, `shared_typed_transfer` 1, `shared_bytes_copy_caller` 1, `shared_prefix_driver` 1 | the handle holds a strong or weak credit, so the control block is allocated and its header initialized; for a strong handle the payload is initialized and the strong word is at least 1 |
| K: the counter kernels of `src/shared/count.rs` | 25 | `shared_count_credit` 15, `shared_release_caller` 2, `shared_cyclic_publish` 2, `shared_source_retirement` 2, `shared_buffered_clone_caller` 2, `shared_last_weak` 1, `shared_release_credit` 1 | the word the method loads is the word of a block in the phase its caller holds a credit for (`old >= 1` at a release, `shared_valid` with `phase == 1` at a strong clone, `bytes <= isize::MAX` at a retirement) |
| F: constructor functions that hold a fresh `Allocation` | 17 | `shared_header_caller` 10, `shared_slice_copy_caller` 3, `shared_value_caller` 2, `shared_bytes_copy_caller` 1, `shared_payload_extent` 1 | the pointer is the one `Allocation::new` got from `storage::allocate` for `allocation_layout::<C, P>(value)`, and `Layout::extend` placed the payload inside it |
| V: bodies of crate-private unsafe functions (`control`, `clone_into`, `control_from_value`) | 13 | `shared_header_caller` 5, `shared_bytes_copy_caller` 3, `shared_value_caller` 2, `shared_prefix_driver` 2, `shared_pointer_frame` 1 | the argument of the library caller (group F or L) |
| M: macros that expand at user sites (`rc_unsize`, `arc_unsize`, the weak and pin forms, `downcast`) | 11 | `shared_header_caller` 4, `shared_payload_extent` 4, `shared_typed_transfer` 3 | the credit moved through `into_raw` inside the expansion, and the compiler's unsizing coercion |
| A: `Allocation::new`, `data`, `drop` | 3 | `shared_value_caller` 2, `shared_data_caller` 1 | as F, for the allocation guard itself |
| C: the cyclic constructors | 3 | `shared_value_caller` 2, `shared_header_caller` 1 | the construction weak credit keeps the forgotten allocation alive |
| I: the two `assume_init` | 3 | `shared_typed_transfer` 2, `shared_header_caller` 1 | the credit from `into_raw` in the same function, and the caller's promise that the payload is initialized |
| U: `try_increment_strong_count`, `decrement_strong_count` | 2 | `shared_header_caller` 1, `shared_typed_transfer` 1 | the caller's promise only |

The 16 rows under `src/budget*` are `shared_typed_transfer` 12,
`shared_count_credit` 2 and `shared_layout_extent` 2: forwarding bodies that
reach the ledger through `Rc::as_ref`, `Rc::try_clone` and `Rc::try_new` (and
the `Arc` forms). Their premise is that of groups L and F. (The two
`shared_release_credit` rows under `src/budget*` are `direct-source` already.)

### The invariant of a live control block

In the words of `tools/memory-proof/shared.verus.rs`, the invariant is
`shared_valid(strong, weak, phase, MAX_COUNT)` together with `raw_valid(h)` of
the header storage. `strong` and `weak` are not machine words there: they are
ghost credits, the numbers of live handles. Against the product words of an
`Rc` block (`LocalCount`):

| Phase | Strong word | Weak word | Storage |
| --- | --- | --- | --- |
| 0, constructing (cyclic) | 0, or `retired_state(layout.size())` under a metered policy | number of `Weak` handles, the construction weak included | allocated, header initialized, payload not |
| 1, live | number of `Strong` handles, in `1..=MAX_COUNT` | number of `Weak` handles plus the implicit one | allocated, header and payload initialized |
| 2, payload destruction | 0, then `retired_state(bytes)` under a metered policy | number of `Weak` handles plus the implicit one held by `WeakRelease` | allocated, header initialized |
| 3, retired | as left by phase 2 | number of `Weak` handles | allocated while the weak word is not 0 |

For `Arc` (`AtomicCount`) the strong word also carries the rejected
reservations of `buffered_clone_strong` that are not yet rolled back, and the
weak word the `RETIRED` flag and the transient `LOCK` of `unique`.

So the invariant is a relation between a block and the set of all handles
that point to it. It is not a predicate over the fields of one value. A
predicate over one handle (`1 <= strong word <= MAX_COUNT`, `weak word >= 1`)
is not preserved by the writers: `Strong::drop` on one of two handles keeps it
for the other only if the word counted both.

### Constructors and writers of the header words

Every function body of the shared files is pinned as compacted text by
`shared_bindings.PHASES`; the list below is read from it.

| Kind | Sites |
| --- | --- |
| Header constructor | the one `Control { strong, weak, policy, data: () }` literal, in `Allocation::new` |
| Counter writers (`LocalCount`) | `increment` (through `clone_strong`, `clone_weak`, `upgrade`), `release` (and `release_weak`), `take_last`, `publish`, `retire` |
| Counter writers (`AtomicCount`) | `buffered_clone_strong`, `increment`, `clone_weak`, `upgrade`, `release`, `release_weak`, `take_last`, `publish`, `retire`, `unique` |
| Calls of the writers | `clone_strong`: `Strong::try_clone`. `clone_weak`: `Strong::try_downgrade`, `Weak::try_clone`. `upgrade`: `Weak::try_upgrade`, `Strong::try_increment_strong_count`. `release`: `Strong::drop`, `Strong::into_inner`. `release_weak`: `WeakRelease::drop`. `take_last`: `Strong::try_unwrap`, `Strong::try_make_mut`. `publish`: the two cyclic constructors. `retire` (through the free `retire`): `try_unwrap`, `into_inner`, `drop_slow`, `try_make_mut`. `unique`: `get_mut`, `try_into_pin`, `try_make_mut` |
| Policy word | `ManuallyDrop::take` in `Allocation::drop` and `WeakRelease::drop` |
| Handles created | `Strong` literals in `Allocation::finish`, the two cyclic constructors, `try_clone`, `try_upgrade`, `from_raw`; `Weak` literals in `new` (empty), the two cyclic constructors, `try_downgrade`, `try_clone`, `from_raw` |
| Handles retired without `Drop` | `into_raw` (both types), `try_unwrap`, `into_inner`, `mem::forget` of the allocation guard and of the construction weak, the store `this.ptr = ptr` and the replacement `*this = a.finish(ptr)` in `try_make_mut` |
| Public unsafe entries | `Strong::from_raw`, `Weak::from_raw`, `try_increment_strong_count`, `decrement_strong_count`, the two `assume_init`, `into_pin_unchecked`, `into_inner_unchecked`; the macros of group M |

### Why the approved bases do not close the groups

| Basis | Needed by | Why it does not apply as defined |
| --- | --- | --- |
| `instantiated-kani` (and rules A, B, C on top of it) | L, K, C, I, and the 16 budget rows | The basis needs an owner invariant that each harness assumes on entry and an inductive closure over the owner's writers, pinned by the scanner (`scripts/owner_closure.py`: a struct, its words as fields, literals, assignments and lends). The invariant here is the count relation above. Its induction is over the sites that create and retire handles, with the counter word changing by the same amount; that is the argument of `pinned-ownership-induction`, which the rule limits to the charge-ownership premise of the four credit contracts of unit 2 |
| `instantiated-kani` with `Allocation<C, P>` as the owner | A, F, V | `Allocation` is a struct with one literal and no writer, so its sites fit the scanner. Three points are outside the definition: (1) the rule lists a zero-sized element for whole methods and sized elements for pointer-free capacity paths, and every `Allocation` method reads or writes the header through the pointer at a layout that is never zero-sized (whole methods on stubbed storage are rule E, approved for `Vec<u8>` only and not applied); (2) `check_instantiated` requires every row in a function of the owner generic in its element type, and the rows of F and V are in `Strong` constructors and in `control`/`clone_into`; (3) the local facts at the rows of F and V (the payload type's layout is the `value` passed to `Allocation::new`; a source slice is apart from the new allocation) sit at calls of `core` functions (`ptr::write`, `copy_nonoverlapping`, `NonNull::new_unchecked`), and rule A discharges a local fact only at a product callee replaced by a precondition stub or by a verified maintained caller of the product function |
| `instantiated-kani@method` | K | Admits the four `LedgerCell` methods and the two `budget` methods of `src/budget/owned.rs`, by name |
| `relaxed-projection` | the `AtomicCount` rows of K | Exactly and only the location `ConcurrentMemoryBudget::used` behind `LedgerAtomic` |
| `trust-boundary` | M, I | The premise is not one item: the credit comes from an `into_raw` call inside the expansion or the function (library code), and only the rest is the caller's promise or the compiler's coercion |
| `trust-boundary` | U | Applies: each of the two rows is inside a public unsafe fn and its premise is that function's documented caller contract. See "Group U" below |

Twelve rows of `shared_header_caller` are a `NonNull::new_unchecked` of a
pointer that was just read out of a `NonNull` and cast (`control` for `[T]`,
`str`, `CStr` and the native shapes, `uninit_slice`, the slice `assume_init`,
`into_slice`, `into_bytes`, the four unsizing macros). The maintained contract
asks `raw_valid(h)` of them; what they need is that a `NonNull` is not null.
That is a `core` fact, but rule C admits `core-semantics` conjuncts only for a
safe slice beside an owner invariant, and the contract-level `trust-boundary`
check is written for a public unsafe fn. They stay stated.

### Probes (disposable copy, not committed)

Kani 0.68.0, CBMC 6.11.0, on a copy of `336ef86` with three harnesses appended
to `src/shared/proofs.rs`; `Rc<u64>`, `Unmetered`:

| Probe | Result |
| --- | --- |
| a live block with arbitrary words `1..=MAX_COUNT`; `try_clone` and `try_downgrade` change exactly one word by one or refuse at `MAX_COUNT` with no change | verified, 1.0 s |
| the same block; `drop` of the handle: `strong - 1`; at 1 with other weak owners the word is 0 and the weak word falls by one; at 1 and 1 the block is freed | verified, 0.8 s, 3 of 3 covers |
| `Allocation::<LocalCount, Unmetered>::new` over every valid value `Layout` on Kani's allocator, then the guard dropped: the fields equal `allocation_layout(value)` and the payload fits behind the offset | verified, 1.8 s, 1 of 1 cover |

They show that per-transition harnesses over every counter word are feasible
at an `Rc` instantiation. They are not evidence for any row: no basis admits
them, and the fixture writes the two words itself.

### Decisions for the owner

1. **Credit induction for handles (groups L, C, the `LocalCount` rows of K,
   the `Rc` rows under `src/budget*`; about 65 rows at `Rc`).** Approve a basis
   for "a live handle holds one credit of its block", in the manner of
   `pinned-ownership-induction`: the sites that create or retire a `Strong` or
   `Weak` and the calls of the counter writers pinned by the scanner, each
   mapped to an actual-Rust Kani harness that runs the real function from a
   block with arbitrary words and shows the word moved by exactly the handles
   created or retired; trusted: move semantics and at-most-once `Drop`. This
   would be a new checker beside `scripts/charge_closure.py`, a `cfg(kani)`
   harness file under `src/shared/`, a rule text here and its wiring in
   `premise_status.py`. Without it these rows stay stated.
2. **`Allocation` as an owner (groups A, F, V; 33 rows).** Approve the three
   points of the table above: sized whole-method harnesses on Kani's allocator
   model, rows in functions that hold the guard, and Kani's own pointer checks
   of the real constructor as the discharge at a `core` callee.
3. **Arc.** Either a trusted fact for the two `AtomicCount` words in the
   manner of `relaxed-projection`, or the Arc rows of K (14) stay stated with
   the Loom and reduced-count evidence they have today.
4. **Rows of K that hold for every word** (`load`, `new`, `initial_weak`,
   `live_count`, `external_weaks`, `take_last`, `unique`, `publish` of both
   counters and `observed_live_word`; 17 rows).
   They are bound to `shared_count_credit` and `shared_cyclic_publish`, whose
   `requires` they do not need. Rebinding them to contracts without a
   `requires`, or admitting them to `instantiated-kani@method`, is a rule
   change and was not done.
5. **The twelve `NonNull` rows.** Whether "a `NonNull` is not null" may be
   bound as `core-semantics`.

### Group U: the two public unsafe count functions as `trust-boundary`

Applied on 2026-12-08 on the precedent of `string_raw_parts_caller` (unit 9).
No file under `src/` changed (`git diff 336ef86 -- src` is empty), so no
machine-code comparison applies.

| Row | Function (`src/shared.rs`, `impl Strong<T, C, P>`) | Documented caller contract |
| --- | --- | --- |
| `unsafe { counts(ptr) }` | `pub unsafe fn try_increment_strong_count(ptr)` | "ptr names a live allocation of this exact type with an existing strong credit" |
| `unsafe { Self::from_raw(ptr) }` | `pub unsafe fn decrement_strong_count(ptr)` | "ptr owns one live strong credit of this exact type, which is consumed" |

Neither function has a caller inside the library, and each body passes the
caller's pointer on unchanged. The premise of the row (the header behind `ptr`
is a live allocation; one strong credit exists for the handle that `from_raw`
builds) is the caller's promise and nothing else. The rows that follow in the
same execution (`Counter::upgrade`, and `Strong::drop` of the rebuilt handle)
are other rows, of groups K and L, and stay stated.

**Contracts** (`tools/memory-proof/shared.verus.rs`). The two rows were bound
to `shared_header_caller` and `shared_typed_transfer`. They are now bound to
their own maintained callers, whose `requires` is one spec:

```
spec fn shared_raw_credit_contract(h:RawStorage,strong:usize)->bool {
    raw_valid(h) && strong>=1
}
fn shared_raw_increment_caller(h:RawStorage,strong:usize)->(address:usize)
    requires shared_raw_credit_contract(h,strong),
    ensures doc_non_null_new_unchecked(address),strong>=1,
{
    representation_caller(h)
}
```

`shared_raw_decrement_caller` has the same text under its own name.
`shared_bindings.RAW_COUNT` routes the two blocks by function name, and
`shared_bindings.CALLERS` lists the product call each caller must contain.
`premise_status.TRUST_BOUNDARY` maps both contracts to `public-unsafe-caller`.

**Check and pins** (`premise_status.check_trusted`, `TRUST_TEXT`). As for the
String contract: the maintained `requires` is exactly the one conjunct, the
spec equals its pinned text, the pinned `pub unsafe fn` signature occurs once,
and every row of the contract is in that function of `Strong` in
`src/shared.rs`. Two optional pins were added to the check for these entries;
they refuse more, and the String entry does not use them:

- `safety`: the function's whole `# Safety` section with its signature line,
  as source text;
- `body`: the whole function with whitespace removed.

**Controls.** Each of the following is refused by the unit test
`test_shared_raw_count_rows_are_exactly_the_public_unsafe_caller_contract`:
a second conjunct, a conjunct placed before the item, and the item replaced by
`raw_valid(h)`; a changed spec; either function made `pub(crate)`; a weaker
`# Safety` text; a body that derives another pointer (`ptr.cast()`); a row in
`from_raw`, in the other count function, in another file or in `Weak`; an item
outside the fixed list. An unverified contract is `unproved`, and the three
contracts the rows came from stay stated. Three Verus controls in
`verify_shared.py --mutations`, each detected: the `requires` removed from
either caller (456 verified, 1 error each) and `raw_valid(h)` removed from the
spec (455 verified, 2 errors); the model itself is 457 verified, 0 errors.

**Checks** (this tree, one at a time; Rust 1.95.0, Verus 0.2026.11.02, z3
4.16.0, Kani 0.68.0, CBMC 6.11.0):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/verify_shared.py` | PASS, 187 shared bindings, model 457 verified and 0 errors | 36 s |
| `python3 scripts/verify_shared.py --mutations` | **did not complete**: the model, the 15 Verus controls (the 3 new ones among them) and 12 of the 13 compiled controls were detected; the last compiled control, `budget-compare`, raised `ValueError: source mutation anchor ... 0` | 4 min 10 s |
| `bash scripts/verify.sh --area shared --check models --check kani` | PASS: `verify_shared.py`; Kani 20 of 20 `shared::proofs` and 2 of 2 `budget::concurrent::proofs` | 1 min 28 s |
| `python3 scripts/test_verify.py` | 99 tests OK (98 and the new one) | 2 min 29 s |
| `python3 scripts/check_unsafe_inventory.py` | OK, 608 blocks, 187 shared bindings | 14 s |
| `bash scripts/verify.sh` (quick) | PASS: runner, format, tests, clippy all features and core | 3 min 2 s |

The `budget-compare` anchor of `scripts/verify_shared.py`
(`.compare_exchange(used, next, Ordering::Relaxed, Ordering::Relaxed)` in
`src/budget/concurrent.rs`) does not occur in that file at `336ef86` either:
the call moved into `src/budget/concurrent/ledger_atomic.rs` with the
`LedgerAtomic` wrapper. The control belongs to the budget ledger (unit 2) and
was not changed here; it is reported to the coordinator. Until it is fixed,
`verify_shared.py --mutations` cannot pass on any tree, and the certificate
stage `shared` runs that command.

A first quick `verify.sh` run failed at `format` because the fresh container's
1.95.0 toolchain had no `rustfmt` component; after installing `rustfmt` and
`clippy` the run above passed. Not run: `scripts/source_certificate.py` (the
full campaign), Loom, Miri, `verify_owner_protocol.py` (no file it hashes for
the foundation areas changed except `scripts/shared_bindings.py` and
`scripts/premise_status.py`), `owner_closure.py --controls` (no owner, wrapper
or harness was added).

**Row counts for the unit** (dispositions of the shared bindings under
`src/shared.rs` and `src/shared/`, computed with `premise_status.disposition`
from the bindings of `336ef86` and of this tree and the verified functions of
the `verify_shared.py` run above):

| Disposition | Before | After |
| --- | ---: | ---: |
| solver-and-source-connected | 13 | 13 |
| `trust-boundary` | 0 | 2 |
| premise-stated-not-proved | 121 | 119 |
| total | 134 | 134 |

By the same two rows the certificate's stated count would go from 853 to 851
and `trust-boundary` from 5 to 7; the certificate was not run. The 16 stated
rows under `src/budget*` are unchanged.

**Rows left stated** (119): groups L (44), K (25), F (17), V (13), M (11),
A (3), C (3) and I (3), each for the reason in "Why the approved bases do not
close the groups" above.

### Pinned credit induction for Rc (owner decision 1 of 2026-12-08): closure built, no row assigned

The owner approved question 1 on 2026-12-08; the record is the subsection
"Unit 6 decisions (owner, 2026-12-08)" on `claude/busy-turing-9o50cg`
(`773804b`). This step builds the closure the decision describes. It assigns
the basis to no row yet: two points the decision does not settle are put to the
owner below, and the status of every row is unchanged.

The only files under `src/` that changed are `cfg(kani)` proof files:
`src/shared/credit_proofs.rs` (new) and four lines of `src/shared/proofs.rs`
that include it (`git diff 336ef86 --stat -- src`). No machine-code comparison
applies.

**Rule text (draft, for the "Rule" section when rows are assigned).**

> **`pinned-credit-induction`.** The premise it covers is "a live `Strong` or
> `Weak` handle of an `Rc` holds one credit of its block": while the handle
> exists the block is not deallocated and its header is initialized, the strong
> word is at least 1 while a `Strong` handle exists, and the weak word is at
> least 1 while a `Weak` handle or a strong credit exists. It is reported under
> its own name and is never merged into `pinned-ownership-induction`, any form
> of `instantiated-kani` or any other basis. It is not a solver proof. The
> checker `scripts/credit_closure.py` establishes:
>
> 1. *Inventory.* From the scanner (`state_sites`, `unsafe_sites`) over the
>    non-proof shared files: every literal of a header word, every literal of
>    a `Strong` or `Weak` (`ptr` field), every assignment to a handle or its
>    pointer, every `mem::forget`, every `Cell::set` of `LocalCount`, every
>    borrow of the header policy, and, counted in the scanner's body rows, every
>    call of a counter writer, of `ManuallyDrop::new(this)`, of `from_raw`, of
>    `retire`, `drop_slow`, `WeakRelease` and `Allocation::new`; the `from_raw`
>    blocks of the macros. The inventory must equal the pinned table (a site
>    without an entry, an entry without a site and a changed count are refused).
> 2. *Harnesses.* Every site's function is mapped to actual-Rust Kani harnesses
>    of `src/shared/credit_proofs.rs` at `C = LocalCount` that run the real
>    function. A block that exists on entry has arbitrary words of its phase,
>    assumed only in three pinned fixture helpers (live: `1..=MAX_COUNT` both;
>    a held weak: weak `2..=MAX_COUNT`; retired: strong 0, weak
>    `1..=MAX_COUNT`). Each harness asserts that the two words move by exactly
>    the handles created or retired, or do not move on a refusal. The checker
>    pins every item of the proof file by sha256, refuses an assumption outside
>    the helpers and `kani::any_where`, requires the first harness of a site to
>    contain the call of its function, and the run requires every harness
>    verified with every cover satisfied.
> 3. *Closure.* `closed` when every harness of every site is verified.
> 4. *Trusted:* move semantics and at-most-once `Drop` (compiler item); Kani's
>    own boundary. The instantiations are listed with the rows: `Rc<u64>`,
>    `Rc<[u64]>` of length 2, `Rc<str>`, `Rc<dyn Any>`, `Unmetered` and, for
>    retirement, `Budget::Limited`. Arc is not covered.

**Inventory** (`python3 scripts/credit_closure.py`): 90 site keys (91 occurrences; the
header literal calls `C::new` twice).

| Disposition | Sites | What |
| --- | ---: | --- |
| `harness` | 84 | 53 calls, 10 handle literals (the empty `Weak::new` and `Allocation::finish` among them), 7 `mem::forget`, 5 `Cell::set`, 3 macro blocks (`rc_unsize`, `rc_weak_unsize`, `downcast`), 2 header words, 2 handle assignments (`try_make_mut`), 2 policy borrows |
| `trust` | 2 | the literals of `pub unsafe fn Strong::from_raw` and `Weak::from_raw`: the credit is the caller's promise, and the clause of each `# Safety` section is pinned on the source |
| `arc` | 2 | the `from_raw` blocks of `arc_unsize` and `arc_weak_unsize` |
| `other` | 2 | in `WeakRelease::drop`: `alloc::boxed::Box::from_raw` (the deallocation) and `Accounting::release` (the ledger) |

**Harnesses** (`shared::proofs::credit::`, Kani 0.68.0, CBMC 6.11.0; 15 of 15
verified, 23 of 23 covers satisfied, 28 s of solver time in total):

| Harness | Runs | Asserts |
| --- | --- | --- |
| `credit_allocation_new_writes_the_given_words` | `Allocation::new` for every `strong` argument, `Unmetered` and `Budget::Limited`; the guard dropped | words `(strong, 1)`; `(retired_state(size), 1)` for a metered `strong == 0`; ledger back at 0 |
| `credit_sized_constructors_start_with_one_strong_credit` | `try_new`, `try_new_in`, `try_new_with_in` (accepted and refused), `try_new_uninit`, `try_new_zeroed`, `assume_init`, `try_clone_payload_with`, `try_from_ref` | each new block `(1, 1)`; the source block unchanged |
| `credit_slice_constructors_start_with_one_strong_credit` | `try_from_slice`, `try_copy_from_slice`, the uninit and zeroed slices, slice `assume_init`, `try_init_slice_in` | `(1, 1)` |
| `credit_converting_constructors_start_with_one_strong_credit` | `try_from_array`, `try_into_array` (accepted and refused), `into_slice`, `try_from_str`, `into_bytes`, `try_from_box_with` | `(1, 1)` across each typed transfer |
| `credit_vector_constructors_start_with_one_strong_credit` | `try_from_vec_in`, `try_from_std_vec` | `(1, 1)` |
| `credit_clone_and_downgrade_add_one_credit` | `try_clone`, `try_downgrade`, then the drop of the new handle | one word plus one, or a refusal at `MAX_COUNT` with no change; the drop restores it |
| `credit_drop_releases_one_strong_credit` | `Strong::drop` | `strong - 1`; at 1 the weak word falls by one; at `(1, 1)` the block is freed |
| `credit_metered_drop_retires_the_strong_word` | the same under `Budget::Limited`, then the last weak credit | the strong word is `retired_state(bytes)`; the last weak refunds exactly `bytes` |
| `credit_unwrap_takes_only_the_last_strong_credit` | `try_unwrap`, `into_inner` | the value only at `strong == 1`; else the handle returned unchanged, or `strong - 1` |
| `credit_raw_pointer_keeps_the_credit` | `into_raw`, `try_increment_strong_count`, `decrement_strong_count`, `from_raw` | words unchanged by the raw round trip; one credit added and released |
| `credit_weak_of_a_live_block` | `try_upgrade`, `Weak::try_clone`, `into_raw`, `from_raw`, `Weak::drop` | one word by one or refused; drop gives `weak - 1` |
| `credit_weak_of_a_retired_block` | the same on a retired block, and the empty handle | upgrade is `None` with no change; the last weak frees |
| `credit_cyclic_constructors_publish_one_strong_credit` | `try_new_cyclic`, `try_init_cyclic_in`, with a callback that may keep a weak clone and may refuse | `(0, 1)` inside the callback and no upgrade; `(1, 1 + kept)` after publication; a refusal leaves only the kept weak |
| `credit_make_mut_moves_exactly_one_strong_credit` | `try_make_mut` | unique: unchanged; moved: new block `(1, 1)`, old `(0, weak - 1)`; cloned: new `(1, 1)`, old `(strong - 1, weak)` |
| `credit_unsizing_and_downcast_keep_the_credit` | `rc_unsize!`, `rc_weak_unsize!`, `downcast` (refused and accepted), `pin_rc_unsize!` | words unchanged |

**Controls.** Refused by `credit_closure.py --controls` (16): a new handle
literal; a handle retired by a new `mem::forget`; a counter writer call added; a
`Cell::set` added; a handle pointer assigned; a writer call removed; a harness
with an added `kani::assume`; a fixture helper with a wider assumption; a
harness assertion removed; the credit clause removed from `Strong::from_raw`;
an entry without a site; a changed site count; a function disposition without
a site; a harness that does not run its site's function; a trust disposition
outside the two constructors; a closure reported closed with any one harness
not verified. Detected by Kani (`--kani-controls`, 8), each a failed assertion
of the named harness in `credit_proofs.rs`:

| Control | Product defect (in a disposable copy) | Harness |
| --- | --- | --- |
| `credit-clone-without-increment` | `try_clone` without `clone_strong` | clone and downgrade |
| `credit-downgrade-without-increment` | `try_downgrade` without `clone_weak` | clone and downgrade |
| `credit-header-two-weak` | the header literal with a weak word of 2 | allocation |
| `credit-release-two` | `LocalCount::release` subtracts 2 | drop |
| `credit-take-last-keeps-the-word` | `take_last` stores 1 | unwrap |
| `credit-make-mut-keeps-the-implicit-weak` | `try_make_mut` without `drop(WeakRelease(old))` | make_mut |
| `credit-publish-two` | `LocalCount::publish` stores 2 | cyclic |
| `credit-upgrade-of-a-retired-block` | `LocalCount::increment` admits a word of 0 | retired weak |

**Wiring.** `scripts/verify_shared.py` runs `credit_closure.check` on every
run, its Kani job expects the 20 model harnesses and the 15 credit harnesses
(35), and its summary lists them. `scripts/test_verify.py` has
`test_credit_closure_pins_every_rc_handle_and_counter_site`.
`scripts/premise_status.py` is not changed: no disposition is added until a
row can have it.

**Checks** (this tree, one at a time):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/credit_closure.py --controls --kani --kani-controls` | 90 sites; 15 harnesses verified, 23 covers; 16 controls refused; 8 Kani controls detected; state `closed+trust` | 1 min 27 s |
| `python3 scripts/verify_shared.py --kani` | PASS: 187 bindings, model 457 verified and 0 errors, Kani 35 of 35, 2 of 2 budget, 6 of 6 reduced-count | 2 min 21 s |
| `python3 scripts/test_verify.py` | 100 tests OK | 2 min 30 s |
| `bash scripts/verify.sh` (quick) | PASS: runner, format, tests, clippy all features and core | 2 min 46 s |
| `python3 scripts/check_unsafe_inventory.py` | OK, 608 blocks | 14 s |

Not run: `verify_shared.py --mutations` (it stops at `budget-compare`, see
"Group U"), `scripts/source_certificate.py`, Loom, Miri.

**Why no row is assigned yet: two questions for the owner.**

6. *Public unsafe handle entries.* The closure is `closed+trust`: it rests on
   the two `from_raw` literals, whose credit is the caller's promise. Decision
   1 trusts move semantics and at-most-once `Drop` only. In
   `pinned-ownership-induction` such rows needed the separate basis
   `pinned-ownership-induction+trust` (owner rule of 2026-12-01). May the rows
   be reported as `pinned-credit-induction+trust` under the same condition
   (the credit clause pinned in the `# Safety` text)? Every function that
   takes an existing handle can meet a handle built by `from_raw`, so without
   this no such row can have the basis.
7. *Rows generic in the counter.* 24 of the 32 candidate rows are in functions
   generic in `C` (`Strong<T, C, P>`, `Weak<T, C, P>`, the free `counts`); one
   row is the Rc code and the Arc code. Decision 1 says Arc is not covered. May
   such a row have the basis with the instantiation `C = LocalCount` listed (as
   an `instantiated-kani` row lists `T = ()`), or does it stay stated until Arc
   is covered? Only the rows that are Rc code alone would then move (the two
   `LocalCount` release bodies and the six `OwnedBudget` forwarding rows).

**Candidate rows once both are answered** (premise is the credit and the
header storage only; counted from the bindings of this tree):

| Rows | Contract | Where |
| ---: | --- | --- |
| 19 | `shared_header_caller` | header access through a handle that exists on entry: `counts`, `data`, the ten `Strong` and `Weak` methods of `src/shared.rs` that call them or read the policy, the publication of `try_init_cyclic_in`, `try_into_pin`, `into_slice`, `into_bytes`, `try_init_slice_in` and the two handle rows of `try_make_mut` |
| 5 | `shared_release_caller` | `Strong::drop`, `Strong::into_inner`, `WeakRelease::drop`, `LocalCount::release`, `LocalCount::release_weak` |
| 1 | `shared_last_strong` | `Strong::drop` calling `drop_slow` |
| 1 | `shared_typed_transfer` | `Pinned::as_ref` |
| 6 | `shared_typed_transfer` | the `OwnedBudget` forwarding bodies under `src/budget/owned.rs` |

Not candidates, and why: the payload rows of group L (`shared_value_caller`,
`shared_bytes_copy_caller`, `shared_payload_extent`, `shared_prefix_driver`)
also need the payload's place inside the allocation, which is question 2;
`shared_source_retirement` also needs `Layout::for_value(..).size() <=
isize::MAX`; the `shared_count_credit` rows carry `strong < maximum`, which no
caller establishes (question 4); the fresh-allocation rows inside
`try_clone_payload_with` and `try_make_mut` are group F.

### Applied by precedent (owner's precedent rule of 2026-12-08)

The record is "Precedent rule (owner decision of 2026-12-08)" on
`claude/busy-turing-9o50cg` (`480229a`). It applies questions 4, 5, 6 and 7 and
keeps the two rows of group U. Questions 2 (`Allocation` as an owner) and 3
(Arc) are not decided, and nothing was done on them. No product file changed:
under `src/` only the `cfg(kani)` proof files of the previous subsection
differ from `336ef86`.

| Item | Rows | New disposition | Precedent | Instantiation |
| --- | ---: | --- | --- | --- |
| Question 6 and 7: rows whose premise is the credit and the header storage | 32 | `pinned-credit-induction+trust` | `pinned-ownership-induction+trust` (owner rule of 2026-12-01) for the `from_raw` promise; `instantiated-kani` listing `T = ()` for the rows generic in `C` | 24 rows: `C = LocalCount` (Rc), Arc not covered; 8 rows: Rc code only. Harness payloads `u64`, `[u64]` of length 2, `str`, `dyn Any`; `Unmetered` and `Budget::Limited` |
| Question 4: `LocalCount` bodies that hold for every word | 8 | solver-and-source-connected (`no-premise`) | the no-premise contracts (`empty_owner`, `shared_increment_caller`) | every `usize` word (Verus) |
| Question 5: bare `NonNull::new_unchecked` of a pointer read from a `NonNull` | 8 | `trust-boundary`, item `core-semantics` | the owner's rule that a Rust guarantee is not blocked | none (a type guarantee) |
| Group U: the two public unsafe count functions | 2 | `trust-boundary`, item `public-unsafe-caller` | `string_raw_parts_caller` (2026-11-29) | none |

**Questions 6 and 7.** `premise_status.py` has the dispositions
`pinned-credit-induction` and `pinned-credit-induction+trust` (named bases,
counted separately). `credit_basis` grants a row the `+trust` form only when
all of the following hold: the row is in `credit_closure.ROWS` under one of the
contracts listed for its function (and, in `try_make_mut`, is one of the two
pinned blocks); the marker `credit-closure:checked` is in the verified set
(the certificate adds it after `credit_closure.check` and `check_rows` pass on
the source, which includes the pinned `# Safety` clause of both `from_raw`
functions); all 15 harnesses and all 8 Kani product-defect controls are in the
verified set. The plain form is never granted while the closure rests on the
two `from_raw` literals. `check_rows` refuses an entry without a bound row and
pins that `OwnedBudget` holds an `Rc`.

**Question 4.** Four maintained functions without a `requires`
(`tools/memory-proof/shared.verus.rs`): `shared_count_read_caller` (`load`,
`new`, `initial_weak`, `live_count`, `external_weaks`),
`shared_take_last_caller`, `shared_unique_caller`, `shared_publish_caller`.
Each restates the pinned `LocalCount` body over an arbitrary word and states
what it returns. They are restatements: the connection to the product body is
the text pin of `shared_bindings.PHASES`, as for every maintained caller.
`shared_bindings.TOTAL_KERNELS` routes the 8 bodies;
`premise_status.check_total_kernels` refuses a `requires` on any of the four
and a row outside a `LocalCount` method of that name. A first form of this
step (`3b6358c`) also routed the 9 `AtomicCount` bodies of the same names and
`observed_live_word`; after the owner's decision on question 3 they are back
on their stated contracts, and the model of `observed_live_word` was removed.

**Question 5.** One contract, `shared_non_null_caller`, whose `requires` is the
one spec `shared_non_null_source(address)` (`address != 0`).
`shared_bindings.NON_NULL_ROWS` pins the 8 blocks, each with the statement
directly before it that reads the operand out of a `NonNull`
(`NonNull::slice_from_raw_parts`, `Self::into_raw(this)`, or `__ptr.as_ptr()`
of the `NonNull` the weak macros map over). `check_trusted` requires exactly
that adjacency on the source, a block that is `NonNull::new_unchecked` and has
no `from_raw`, and every bound row in the table. Of the 12 rows named in the
design, 4 are not bound here because their block also calls `from_raw`:
`into_slice` and `into_bytes` have the credit basis above; the blocks of
`rc_unsize` and `arc_unsize` stay stated (the first is a user-site expansion
whose credit row was not put in `ROWS`, the second is Arc).

**Rows moved** (old contract, new contract, site, function, new disposition;
every old disposition is premise-stated-not-proved):

| Old contract | New contract | Site | Function | New disposition | Instantiation |
| --- | --- | --- | --- | --- | --- |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:131` | `counts` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:140` | `data` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:306` | `Strong<T,C,P>::try_init_cyclic_in` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:318` | `Strong<T,C,P>::try_unwrap` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:364` | `Strong<T,C,P>::as_ptr` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:369` | `Strong<T,C,P>::allocation_policy` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:373` | `Strong<T,C,P>::strong_count` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:378` | `Strong<T,C,P>::weak_count` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:405` | `Strong<T,C,P>::get_mut` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:479` | `Weak<T,C,P>::try_upgrade` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:501` | `Weak<T,C,P>::strong_count` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:509` | `Weak<T,C,P>::weak_count` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared.rs:516` | `Weak<T,C,P>::as_ptr` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared/convert.rs:146` | `Strong<[T;N],C,P>::into_slice` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared/convert.rs:164` | `Strong<str,C,P>::into_bytes` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared/pinned.rs:32` | `Strong<T,C,P>::try_into_pin` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared/value.rs:112` | `Strong<T,C,P>::try_make_mut` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared/value.rs:128` | `Strong<T,C,P>::try_make_mut` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_header_caller` | `shared_header_caller` | `src/shared/value.rs:220` | `Strong<[T],C,P>::try_init_slice_in` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_last_strong` | `shared_last_strong` | `src/shared.rs:463` | `Strong<T,C,P>::drop` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_release_caller` | `shared_release_caller` | `src/shared.rs:158` | `WeakRelease<T,C,P>::drop` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_release_caller` | `shared_release_caller` | `src/shared.rs:334` | `Strong<T,C,P>::into_inner` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_release_caller` | `shared_release_caller` | `src/shared.rs:459` | `Strong<T,C,P>::drop` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_release_caller` | `shared_release_caller` | `src/shared/count.rs:162` | `LocalCount::release_weak` | `pinned-credit-induction+trust` | Rc code only |
| `shared_release_caller` | `shared_release_caller` | `src/shared/count.rs:183` | `LocalCount::release` | `pinned-credit-induction+trust` | Rc code only |
| `shared_typed_transfer` | `shared_typed_transfer` | `src/budget/owned.rs:27` | `OwnedBudget::ledger` | `pinned-credit-induction+trust` | Rc code only |
| `shared_typed_transfer` | `shared_typed_transfer` | `src/budget/owned.rs:31` | `OwnedBudget::limit` | `pinned-credit-induction+trust` | Rc code only |
| `shared_typed_transfer` | `shared_typed_transfer` | `src/budget/owned.rs:35` | `OwnedBudget::occupied` | `pinned-credit-induction+trust` | Rc code only |
| `shared_typed_transfer` | `shared_typed_transfer` | `src/budget/owned.rs:42` | `OwnedBudget::reserved` | `pinned-credit-induction+trust` | Rc code only |
| `shared_typed_transfer` | `shared_typed_transfer` | `src/budget/owned.rs:49` | `OwnedBudget::available` | `pinned-credit-induction+trust` | Rc code only |
| `shared_typed_transfer` | `shared_typed_transfer` | `src/budget/owned.rs:76` | `OwnedBudget::budget` | `pinned-credit-induction+trust` | Rc code only |
| `shared_typed_transfer` | `shared_typed_transfer` | `src/shared/pinned.rs:49` | `Pinned<T,C,P>::as_ref` | `pinned-credit-induction+trust` | C = LocalCount (Rc); Arc is not covered |
| `shared_count_credit` | `shared_count_read_caller` | `src/shared/count.rs:146` | `LocalCount::initial_weak` | `solver-and-source-connected` |  |
| `shared_count_credit` | `shared_count_read_caller` | `src/shared/count.rs:150` | `LocalCount::live_count` | `solver-and-source-connected` |  |
| `shared_count_credit` | `shared_count_read_caller` | `src/shared/count.rs:155` | `LocalCount::external_weaks` | `solver-and-source-connected` |  |
| `shared_count_credit` | `shared_count_read_caller` | `src/shared/count.rs:166` | `LocalCount::new` | `solver-and-source-connected` |  |
| `shared_count_credit` | `shared_count_read_caller` | `src/shared/count.rs:170` | `LocalCount::load` | `solver-and-source-connected` |  |
| `shared_count_credit` | `shared_take_last_caller` | `src/shared/count.rs:190` | `LocalCount::take_last` | `solver-and-source-connected` |  |
| `shared_count_credit` | `shared_unique_caller` | `src/shared/count.rs:206` | `LocalCount::unique` | `solver-and-source-connected` |  |
| `shared_cyclic_publish` | `shared_publish_caller` | `src/shared/count.rs:198` | `LocalCount::publish` | `solver-and-source-connected` |  |
| `shared_header_caller` | `shared_non_null_caller` | `src/shared/unsize.rs:33` | `rc_weak_unsize` | `trust-boundary` |  |
| `shared_header_caller` | `shared_non_null_caller` | `src/shared/unsize.rs:47` | `arc_weak_unsize` | `trust-boundary` |  |
| `shared_header_caller` | `shared_non_null_caller` | `src/shared/value.rs:41` | `[T]::control` | `trust-boundary` |  |
| `shared_header_caller` | `shared_non_null_caller` | `src/shared/value.rs:51` | `str::control` | `trust-boundary` |  |
| `shared_header_caller` | `shared_non_null_caller` | `src/shared/value.rs:197` | `Strong<[T],C,P>::uninit_slice` | `trust-boundary` |  |
| `shared_header_caller` | `shared_non_null_caller` | `src/shared/value.rs:317` | `Strong<[MaybeUninit<T>],C,P>::assume_init` | `trust-boundary` |  |
| `shared_header_caller` | `shared_non_null_caller` | `src/shared/value.rs:408` | `core::ffi::CStr::control` | `trust-boundary` |  |
| `shared_header_caller` | `shared_non_null_caller` | `src/shared/value.rs:445` | `native_shape` | `trust-boundary` |  |
| `shared_header_caller` | `shared_raw_increment_caller` | `src/shared.rs:430` | `Strong<T,C,P>::try_increment_strong_count` | `trust-boundary` |  |
| `shared_typed_transfer` | `shared_raw_decrement_caller` | `src/shared.rs:440` | `Strong<T,C,P>::decrement_strong_count` | `trust-boundary` |  |

**Controls added in this step.** Unit test
`test_unit6_rows_applied_by_precedent_keep_their_pins`: a total-kernel row in
another method, file, type or of another kind; a `requires` added to a total
kernel; the `NonNull` contract with a second conjunct or a changed spec; a
`NonNull` row in another function, file or with another block; a statement
inserted between the `NonNull` read and its block; either trust contract under
the other item; a credit row without the checked closure, without any one
harness, or without any one product-defect control (stated); the payload,
retirement and Arc rows stay stated; the two fresh-allocation header rows of
`try_make_mut` stay stated beside its two credit rows; a `ROWS` entry without
a bound row. Verus (`verify_shared.py --mutations`), each 464 verified and 1
error against 465 and 0 for the model: `live_count` returning any word; word 0
classified live; `take_last` of any word; `unique` ignoring the weak word;
`publish` storing 2; the `NonNull` caller without its `requires`; the
`NonNull` spec true for every address (word 0 classified live went with the
removed model).

**Checks** (this tree, one at a time):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/credit_closure.py --controls --kani --kani-controls` | 90 site keys, 32 rows; 15 of 15 harnesses, 23 of 23 covers; 16 controls refused; 8 Kani controls detected; `closed+trust` | 1 min 37 s |
| `python3 scripts/verify_shared.py --kani` | PASS: 187 bindings, model 465 verified and 0 errors, Kani 35 of 35 (and the 15 credit harnesses again by exact name with their covers), 2 of 2 budget, 6 of 6 reduced-count | 3 min 11 s |
| `python3 scripts/verify_shared.py --mutations` | **did not complete**, as before: 22 of 22 Verus controls detected (7 new), 12 of 13 compiled controls, then the stale `budget-compare` anchor | 5 min 5 s |
| `python3 scripts/test_verify.py` | 101 tests OK (first run: 1 failure, an existing test that lists every disposition name; the two new names were added to it) | 2 min 37 s |
| `bash scripts/verify.sh` (quick) | PASS: runner, format, tests, clippy all features and core | 3 min 11 s |
| `python3 scripts/check_unsafe_inventory.py` | OK, 608 blocks | 14 s |

Not run: `scripts/source_certificate.py`, Loom, Miri, `verify_owner_protocol.py`.
`source_certificate.py` gained the lines that add `credit-closure:checked` and
the detected Kani controls of the shared summary to its verified set; they
were not executed here.

**Counts.** Unit rows (shared bindings under `src/shared.rs` and
`src/shared/`, `premise_status.disposition` on the bindings of `336ef86` and
of this tree, verified set from the `verify_shared.py --kani` summary and the
`credit_closure.py` run above):

| Disposition | `336ef86` | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 13 | 21 |
| `trust-boundary` | 0 | 10 |
| `pinned-credit-induction+trust` | 0 | 26 |
| premise-stated-not-proved | 121 | 77 |
| total | 134 | 134 |

Under `src/budget*`, 6 of the 16 stated rows moved to
`pinned-credit-induction+trust` (the `OwnedBudget` forwarding bodies); 10 stay
stated. By the same 50 rows, and counting this unit only, the certificate
would read: stated down by 50, `trust-boundary` up by 10,
`pinned-credit-induction+trust` 0 to 32, solver-and-source-connected up by 8.
The certificate was not run, and the merged VecDeque unit changes the same
totals independently.

**Rows left stated in the unit (77)**: the payload and extent rows that need
question 2 (groups A, F and V, the payload rows of L, the two fresh header rows
of `try_make_mut` and `try_clone_payload_with`); the 7 `shared_source_retirement`
rows; the 14 `AtomicCount` bodies of K (question 3, below) and `LocalCount::retire`;
the macro rows of group M except the two weak `NonNull` blocks; the three
`assume_init` rows less the slice `NonNull` block.
#### Unit 3 direction: local induction with a checked extension (owner decision of 2026-12-08)

Unit 3 (B-tree) stopped at its design: the tree invariant does not close under
the approved bases (the unit's section on the branch `claude/i16-btree`). The
owner chose this direction on 2026-12-08 and told the unit to proceed:

- **A, local step.** Actual-Rust Kani on the real product functions: an
  operation touches only a node neighbourhood and keeps a node-local condition
  there, for a symbolic node height.
- **B, extension.** Verus on a pointer-free recursive tree model: if every
  operation keeps the local condition, the whole-tree invariant holds for every
  height.
- **C, connection.** The statements proved in A are the hypotheses of B, held
  by pins and deliberate-defect controls. This is a trust boundary of the same
  kind as the existing projection models with their source connection; it is
  not a solver proof and is reported as such.

This approves the direction only. The basis has no name and no rule text yet:
the unit drafts both, and no row changes its disposition until the owner
confirms the rule text.

#### Unit 6 decisions (owner, 2026-12-08)

Unit 6 (shared ownership) stopped at its design and asked five questions (the
unit's section on the branch `claude/i16-shared`). Decisions recorded here as
the owner gives them.

1. **Credit induction for Rc handles: approved.** "A live `Strong`/`Weak`
   handle holds one credit of its block" may be closed in the manner of
   `pinned-ownership-induction`: a scanner-pinned inventory of the sites that
   create and retire handles and call the counter writers, each mapped to an
   actual-Rust Kani harness (the word delta equals the handle delta, from
   arbitrary words), trusting move semantics and at-most-once `Drop`. Rc
   instantiations only; Arc is not covered. It is a basis of its own name, not
   `pinned-ownership-induction` itself; the unit drafts the rule text, pins and
   controls in the pattern of `scripts/charge_closure.py`.

#### Precedent rule (owner decision of 2026-12-08)

A question that has the same pattern as a rule the owner already approved is
applied by that precedent without asking first, and is always reported
afterwards: the docs record names the precedent and marks the item "applied by
precedent", and the report to the owner lists every such item. A new kind of
trust, a new proof form or a wider rule is still asked first.

Applied by precedent to unit 6 (the question numbers are the unit's own):

| Question | Applied | Precedent |
| --- | --- | --- |
| 6: rows whose closure needs the `from_raw` caller promise | reported under the `+trust` form of the unit's credit basis, with the credit clause pinned in the `# Safety` text of both `from_raw` functions | `pinned-ownership-induction+trust` (owner rule of 2026-12-01) |
| 7: rows in functions generic in the counter `C` | may have the basis with the instantiation `C = LocalCount` listed on the row; this says nothing about Arc | `instantiated-kani` lists its instantiations (`T = ()`) |
| 5: `NonNull::new_unchecked` of a pointer read from a `NonNull` | bound as the Rust guarantee that a `NonNull` is not null (`core-semantics`), with the source expression pinned | the owner's rule that a Rust guarantee is not blocked |
| 4: counter rows that hold for every word | rebound to contracts without a `requires`; no new trust | the no-premise contracts (`empty_owner` and the like) |
| the two rows of `try_increment_strong_count` and `decrement_strong_count` | `trust-boundary`, item `public-unsafe-caller`, kept as committed by the unit | `string_raw_parts_caller` (2026-11-29) |

Not decided, not applied: questions 2 (`Allocation` as an owner) and 3 (Arc).

## Unit 4, continued: VecDeque local premises (2026-12-08)

Scope: the 100 binding rows of `scripts/verify_deque.py` (`bindings()`: the
scanner inventory of `src/deque.rs` and `src/deque/`), all of them
`premise-stated-not-proved` at `336ef86`. No product file and no proof module
under `src/` changed: `git diff 336ef86 -- src` is empty, so no machine-code
comparison was needed. Changed: the maintained model
`tools/memory-proof/deque.verus.rs`, the binding tables
`scripts/deque_callers.py`, the checks `scripts/local_acceptance.py`,
`scripts/premise_status.py`, `scripts/verify_deque.py` and
`scripts/test_verify.py`.

### Result

| Rows | Before | After |
| --- | ---: | ---: |
| `instantiated-kani+local` (rule A) | 0 | 40 |
| `solver-and-source-connected` (`no-premise`) | 0 | 6 |
| `premise-stated-not-proved` | 100 | 54 |
| total | 100 | 100 |

Computed from the binding lists of both trees with
`premise_status.disposition` and `check_instantiated`, every owner closed and
the deque model functions and the nine deque Kani harnesses verified (local
script `target/verification/i16/deque-local/counts.py`). On the certificate
counts of the previous subsection this is 853 to 807 stated rows;
`scripts/source_certificate.py` itself was not run.

### Method: entry callers that model the guards

The unit 7 survey left every deque caller stated for two reasons: the storage
premise was `raw_valid(s)` instead of the rule B text, and the local facts
(`index < len`, `len > 0`, ...) were conjuncts of the `requires`. Both are
removed by restating, with no new rule:

- An **entry caller** is a maintained Verus function for one product function
  that is entered with an owner. Its `requires` is exactly the accepted text of
  the closed VecDeque invariant and the pairing:
  `len<=cap<=limit, byte_valid(cap,size), ring_head(head,cap,size), paired_storage(s,cap,size)`.
  This is rule A with (i) and (ii) only and no local fact (as
  `heap_sorted_caller` in unit 7), so no discharge is needed.
- The facts that were stated as local conjuncts are now proved inside the
  entry caller: it models the guard of the product body (`if index >=
  self.len() { return Err(..) }`, `if self.is_empty() { return None }`, the
  early returns of `rotate_left`/`rotate_right` and of `try_shrink_to`, the
  range check of `drain`) and then calls the earlier caller, which keeps its
  `raw_valid`/`ring` form. Verus proves the earlier caller's whole `requires`
  at that call for every word and for both zero-sized and sized elements
  (`size == 0` is a parameter).
- `ring_head(head,cap,size)` is the head conjunct of the Kani closure invariant
  (`if size == 0 || cap == 0 { head == 0 } else { head < cap }`); the lemma
  `closed_ring` derives `raw_valid(s)`, `s.cap == cap` and `ring(head, len,
  cap, size == 0)` from the invariant and the pairing through `paired_raw`.
  The rule B definitions are repeated from the heap model.
- The oracle preconditions of `deque_search_caller` and `deque_retain_caller`
  (`replies@.len() >= len`, `keeps@.len() >= len`) are gone: the oracles are
  read through `reply_of` and `keep_of`, which have no precondition (as `pick`
  in the heap model). These two and `deque_deallocate_caller` are restated in
  place; the other entries are new functions.

What is trusted, as for every maintained caller: the correspondence of an
entry caller to its pinned whole product body is a text comparison and a
review, not a solver proof of Rust semantics. The guards are part of the
pinned texts on both sides (`deque_callers.BODIES` for the product,
`deque_callers.CALLERS` for the model). The instantiations of the closed
owner are those of unit 4: `T = ()` for every constructor and write, where
`head` is 0 and the pointer is dangling (15 head stores are not executed
there and have no sized harness), and four sized types for the capacity
constructors from an empty owner with the storage functions stubbed. They are
listed with every row (`local_acceptance.instantiations`).

This differs from how `scratch_pop_caller` was left in unit 8 (its `0<len`
stayed a conjunct and was reported as not dischargeable). The same
restatement would apply there; it is outside this unit and was not made.

### Contracts moved

| Contract | Rows | Product functions (rows) |
| --- | ---: | --- |
| `deque_segments_entry` | 5 | `as_slices`, `as_mut_slices`, `Drop for VecDeque` and its `Tail` guard, `IntoIter::fold` |
| `deque_get_entry` | 2 | `get`, `get_mut` |
| `deque_swap_entry` | 1 | `swap` |
| `deque_front_entry` | 2 | `front`, `front_mut` |
| `deque_pop_front_entry` | 3 | `pop_front` |
| `deque_pop_back_entry` | 3 | `pop_back` |
| `deque_truncate_entry` | 1 | `truncate` (the direct store and the `pop_back` loop) |
| `deque_contiguous_entry` | 2 | `make_contiguous` |
| `deque_normalize_entry` | 1 | `normalize` |
| `deque_shrink_entry` | 4 | `try_shrink_to` |
| `deque_remove_entry` | 3 | `remove` |
| `deque_rotate_left_entry`, `deque_rotate_right_entry` | 1 + 1 | `rotate_left`, `rotate_right` (mutually recursive, with a `decreases`) |
| `deque_into_vec_entry` | 1 | `into_vec` |
| `deque_drain_entry` | 1 | `drain` (was bound to the bounded scenario `actual_insert_remove_and_drain`) |
| `deque_search_caller` | 2 | `binary_search_by`, `partition_point` |
| `deque_retain_caller` | 6 | `try_retain_mut` and its `Repair` guard |
| `deque_deallocate_caller` | 1 | the `Allocation` guard of `Drop for VecDeque` |
| `deque_empty_owner` (`no-premise`) | 6 | the literals of `new` and `empty` (were bound to the bounded scenario `actual_ring_moves_and_contiguous_growth`) |

`deque_drain_entry` calls the product kernels `slice::geometry::range` and
`Span::try_new` (both with verified specifications) on arbitrary endpoints;
the bodies of `drain` and of `vec::edit::checked_range` are pinned.
`deque_empty_owner` has no `requires` (checked) and proves the invariant of
the constructor words through the product kernel `logical_capacity`, as
`empty_owner` does for Vec. Eight earlier callers now have no row and are
reached only through the entries (`deque_slices_caller`,
`deque_pop_front_caller`, `deque_pop_back_caller`, `deque_contiguous_caller`,
`deque_normalize_caller`, `deque_shrink_caller`, `deque_remove_caller`,
`deque_rotate_caller`).

### Checks, pins and controls

`local_acceptance.check_deque` (called by `check`): the deque files have the
reviewed sha256 (`verify_deque.REVIEWED`) and every pinned body matches; the
set of bound callers is exactly the 18 entries, the callers left stated
(`DEQUE_LEFT`, each with its reason) and `deque_empty_owner`; each entry is
the caller bound to its sites and its product bodies are pinned; the rule B
definitions equal the heap model's text; `ring_head` and `closed_ring` are the
pinned texts and the head conjunct is in the pinned Kani invariant
(`owner_closure.OWNERS`); `deque_empty_owner` has no `requires`. `check`
applies the exact split, the closed owner and the pinned function list of
every row.

| Control | Kind | Count |
| --- | --- | ---: |
| weakened entry callers that Verus must reject (`verify_deque.SOLVER_CONTROLS`, `entry_*` and `closed_ring_head_at_capacity`): a removed or weakened guard in `get`, `swap`, `front`, `pop_front`, `pop_back`, `remove`, `truncate`, `try_shrink_to`, both rotations and `drain`; a removed lemma call; a missing byte bound, pairing, head conjunct or length bound; a wrong stored capacity in the constructor; a head conjunct that admits `head == cap` | solver | 18 |
| `test_deque_entries_refuse_each_unsound_case` (`scripts/test_verify.py`): VecDeque not closed; a local fact, a missing or weakened owner conjunct, raw storage instead of the pairing, a repeated pairing; a changed `ring_head`, `closed_ring` or rule B definition; the Kani invariant without the head conjunct; a row in `slot`, in a growth function, in `Drain` or in another file; a site bound back; an unlisted bound caller; a changed product guard; a model that lost its guard text; a `requires` on `deque_empty_owner` | script | 1 test |

The existing 30 solver controls, 18 text controls and 11 compiled controls of
`verify_deque.py` are unchanged.

### Rows left stated (54)

| Contract | Rows | Reason |
| --- | ---: | --- |
| `deque_get_caller` | 5 | the `unsafe fn slot` (2) and `Drain::next`, `next_back`, `fmt` (3): the index bound is the invariant of the Drain guard (its span lies below the length the drain started with), entered from user code, as `heap_peek_caller` in unit 7 |
| `deque_drain_drop_caller` | 2 | `Finish::drop`: the Drain guard words `start`, `end`, `tail` |
| `deque_copy_ring_caller` | 3 | discharged only by its callers; `Finish::drop` and `try_insert_mut` are not accepted |
| `deque_write_slice_caller`, `deque_clone_slice_caller` | 2 + 2 | discharged only by their callers, none of which is accepted |
| `deque_push_back_caller`, `deque_push_front_caller`, `deque_insert_caller`, `deque_extend_copy_caller`, `deque_resize_copy_caller` | 3 + 2 + 2 + 2 + 3 | `len < cap` (or `len + count <= cap`) is the reservation result of `grow` inside the function. `grow` has no specification, so the entry form cannot prove it; a precondition stub (rule A, Kani) needs a product callee at the row, and the length stores and raw pointer writes have none |
| `deque_front_caller` | 1 | `try_push_front_mut`: `len > 0` after the push, same reason |
| `deque_grow_caller` | 4 | `raw_valid` of the storage returned by the reallocation is the allocator trust item, which rule C does not admit, beside the capacity facts |
| `deque_append_caller`, `deque_split_off_caller`, `deque_clone_slices_caller` | 3 + 3 + 8 | the reservation result or a fresh allocation, and the validity and disjointness of storage of another owner (not a slice argument of the function, so not a rule C conjunct) |
| `deque_raw_parts_caller` | 1 | `try_from_std_in`: storage adopted from std (the std-adoption item) |
| `kani:deque::proofs::actual_ring_moves_and_contiguous_growth` | 6 | the two `unsafe impl` (Send, Sync) and the four `from_vec` rows: the premise is the Vec invariant of the argument, and the rows are outside a Vec function (as `commit_reserved_owner` in unit 4 step E) |
| `kani:deque::proofs::actual_clone_limits_and_consuming_fold` | 2 | the `Retire::drop` store (a guard) and the `original` field of the `Rollback` guard of `try_resize_with` |

Decisions that would close more, not taken here: (1) whether the reservation
result of `grow` (on `Ok`, `len + additional <= capacity`) may be proved by an
actual-Rust Kani harness at `T = ()` and used as the local fact of the growth
functions for rows without a product callee (13 rows: the push, insert,
extend-copy and resize callers and `try_push_front_mut`); (2) a basis for a guard invariant
(Drain: 7 rows, and `slot` and `copy_ring` through it); (3) whether
`deque_raw_parts_caller` may be `trust-boundary` under the std-adoption item.

### Run

One at a time on the final tree (Rust 1.95.0, Verus 0.2026.11.02, z3 4.16.0,
Kani 0.68.0), in a fresh container:

| Check | Result |
| --- | --- |
| `python3 scripts/verify_deque.py --kani --mutations` | pass, 887 s, `complete=True`; maintained callers 459 verified and 0 errors (388 before); 9 Kani model harnesses by exact name; 48 solver controls (18 new) and 18 text controls detected; 11 compiled controls detected; 100 bindings |
| `python3 scripts/owner_closure.py --controls` | pass, 140 s; Buffer, Vec, VecDeque, Scratch, BinaryHeap and ScratchBuf closed; 26 of 26 controls detected |
| `python3 scripts/verify_source.py --group deque-closure` (the closure harnesses the VecDeque owner rests on; without `--mutations`) | pass, 577 s |
| `python3 scripts/test_verify.py` | 99 tests OK (one new) |
| `cargo fmt --all --check`, `bash scripts/verify.sh --check docs` | clean, PASS |

A first run of `verify_deque.py --mutations` stopped at a control of mine
that Verus rightly accepted (`rotate_left` without its `n == len` return is
still safe: it delegates to `rotate_right(0)`); the control was replaced by
`entry_rotate_left_zero_sized` and the run repeated from the start.

Not run: `scripts/source_certificate.py` (the full campaign), the Vec closure
groups of `verify_source.py` and the `deque-closure` mutations (their proof
and product files are unchanged since their recorded runs),
`scripts/verify_owner_protocol.py`, `cargo test`, clippy and Miri (no Rust
file changed).

#### Unit 6, question 3: Arc counter rows stay stated (owner decision of 2026-12-08)

The 14 `AtomicCount` rows of `src/shared/count.rs` stay
`premise-stated-not-proved`. No trusted fact is added for the atomic counter
words. The unit records the existing evidence beside the rows as it is: the
Loom runs and the reduced-count Kani harnesses, with what each covers; that
evidence does not change a disposition.

#### Unit 4 (VecDeque local premises): decisions 2 and 3 (owner, 2026-12-08)

The unit's questions are in its section "Unit 4, continued: VecDeque local
premises".

- **Question 2, approved.** The reservation result of `grow`
  (`Ok` implies `len + additional <= capacity`) may be proved by an actual-Rust
  Kani harness at `T = ()` and used as the local fact of the rows that have no
  product callee to stub (`push_back`, `push_front`, `insert`, `extend_copy`,
  `resize`, `try_push_front_mut`; 13 rows). The instantiation is listed on
  every row.
- **Question 3, approved.** A basis for guard invariants (`Drain` and the rows
  behind it) is wanted. The unit drafts its rule text, pins and controls; the
  draft is reported to the owner with the rows it moves.

Question 4 (`try_from_std_in`, one row) is not decided.

#### Repair of the `budget-compare` control (owner decision of 2026-12-08)

The compiled control `budget-compare` of `scripts/verify_shared.py` searched
for a call text that left `src/budget/concurrent.rs` when the atomic moved into
`LedgerAtomic` (commit `5b1e87a`), so `verify_shared.py --mutations` stopped
with an error on every tree since then, and that control did not run. Unit 6
reported it. The control now mutates the same call at its present text (the
first argument of `self.used.compare_exchange` in `reserve`: `used` becomes
`next`). Run alone on a copy: the mutated source compiles and the
phase/argument binding refuses it.

The full `python3 scripts/verify_shared.py --mutations` was then run on the
tree of `9065ae2`: exit 0, every control detected, including
`budget-compare` (187 bindings; without `--kani`).

#### Vec and Box local premises: applied by precedent (2026-12-08)

The unit's questions are in its section on the branch
`claude/i16-vec-box-local`. Under the precedent rule above:

| Item | Applied | Precedent |
| --- | --- | --- |
| Question 2: a Vec contract whose `requires` is exactly the Vec invariant plus `call_requires` of its callbacks (`initialized_operation`, `complete_splice`, and `retained_loop`, `dedup_loop` after they are restated to the full invariant; rows outside `Vec<T, P, L>` are split off and stay stated) | may be `instantiated-kani` | the rule text "exactly the owner invariant (plus `call_requires`)" and `buffer_collect` (unit 1, step 9) |
| The literal of the `pub unsafe fn Vec::from_raw_parts` (`raw_parts_owner`, 6 rows) | `trust-boundary`, item `public-unsafe-caller`, with the `# Safety` clause pinned | `string_raw_parts_caller` (2026-11-29) |

Not decided, not applied: question 1 (a contract over two Vec owners) and
question 3 (a row bound to a `kani:` harness contract as `instantiated-kani`).

#### Merge of the VecDeque local premises: coordinator verification (2026-12-08)

The unit branch `claude/i16-deque-local` at `003a63c` was merged in `fd9c513`
(labelled WIP). Run by the coordinator on the merged tree, one after another:

| Check | Result |
| --- | --- |
| `python3 scripts/verify_deque.py --kani --mutations` | pass, complete |
| `python3 scripts/owner_closure.py --controls` | pass |
| `python3 scripts/test_verify.py` | 99 tests OK |
| `python3 scripts/charge_closure.py --controls` | pass; 20 scanner, 5 group closure and 7 trust row controls refused |
| certificate recount (local, as in the earlier subsections; the fresh `vec-deque` summary, the other summaries reused) | below |

Not run on the merged tree: `scripts/source_certificate.py`, `cargo test`,
clippy, Miri (the merge changed no Rust file).

| Disposition | Before the merge | After |
| --- | ---: | ---: |
| `solver-and-source-connected` | 125 | 131 |
| `instantiated-kani+local` | 39 | 79 |
| `premise-stated-not-proved` | 853 | 807 |
| total | 1,197 | 1,197 |

The unit's guard-modelling entry callers (rule A with no local fact) were
accepted under the precedent rule: the precedent is `heap_sorted_caller`
(unit 7).

#### Unit 3: exhaustive case split of a local step (coordinator, reported to the owner, 2026-12-08)

The merge neighbourhood ran out of memory in one Kani harness (unit 3's
follow-up report). Splitting that local step into one harness per value of a
bounded word (the separator index, `0..=10`) covers the same inputs as the one
harness, so it is not a height bound and not a weaker statement. It is
admitted as a form of the local step under these conditions, and reported to
the owner as applied:

- the case word and its full range are stated in the statement file, and the
  connection check refuses a case list that is not exactly that range;
- each case harness assumes only its case value beside the pinned assumptions
  of the unsplit harness, and has its covers satisfied;
- a deliberate-defect control shows that a missing case is refused.

Not admitted without an owner decision: pooling the two children into one
object with a weaker frame (the unit's option b), and leaving removal out of
the basis (option d). The remaining insert work (model theorems for the
`commit_insert` row premises, projecting the other callers of `node::insert`)
proceeds; no row changes its disposition before the owner confirms the rule
text.

#### Two trust items approved (owner decisions of 2026-12-08)

- **VecDeque, `try_from_std_in` (1 row, the unit's question 4): approved.**
  The row `deque_raw_parts_caller` may be `trust-boundary` under the item
  "a value handed over by `std`": the pointer, length and capacity are the
  words `std::collections::VecDeque` returns. The function text is pinned, in
  the pattern of the other trust-boundary rows.
- **Hash table, entropy source (7 rows, the unit's question 4): approved.**
  The fixed trust list gets the item "the operating system and C library calls
  of the entropy source behave as documented". The 7 rows of
  `src/collections/hash_map` entropy code are rebound from
  `hash_layout_ranges` to a contract of their own with exactly that item, with
  the call texts pinned and a deliberate-defect control.

Each unit adds the item to the "Trust boundary" section and to
`premise_status.TRUST_BOUNDARY_ITEMS` with these words, and reports the rows
moved.

#### Unit 3: the exhaustive case split may use more than one bounded word (coordinator, reported to the owner, 2026-12-08)

A merge harness with the separator index fixed still ran out of memory (unit
3's report at `6403739`). The admitted form "exhaustive case split of a local
step" may split over several bounded words together (here the separator index
and the two occupancies), under the same three conditions: the words and
their full joint range are stated in the statement file and checked exactly,
each case assumes only its case values beside the pinned assumptions, and a
missing case is refused by a control. The case list is generated, not written
by hand, and the checker compares it with the generated range. Pooling the
children with a weaker frame stays not admitted.

#### NEON lane values and the `Send`/`Sync` rows (owner decisions of 2026-12-08)

- **NEON, approved.** The rows `hash_neon_mask_octet` and
  `hash_neon_nibble_pair` (2 rows) may be `trust-boundary` under the item "the
  compiler, `core` and `alloc` behave as documented": the lane values are the
  documented results of the NEON comparison intrinsics. The `neon_mask` and
  `neon_nibbles` call arguments are pinned.
- **`unsafe impl Send`/`Sync` rows, direction.** These rows are bound to
  contracts that do not speak about them (for the hash table, the default
  `hash_layout_ranges`). The owner wants them rebound to a contract that
  states their real premise, and a way to close them found. Rebinding is a
  correction of the classification and proceeds. The basis that closes them is
  new: it is designed once for every unit that has such rows, drafted with its
  rule text, pins and controls, and reported to the owner; no row gets it
  before the owner confirms the text.

#### `Allocation` as an owner, and contracts over two Vec owners (owner decisions of 2026-12-08)

- **Unit 6, question 2: approved.** `Allocation<C, P>` may be an
  `instantiated-kani` owner (with rule A local facts where needed) for the
  fresh-allocation rows of the shared constructors (the unit's groups A, F and
  V, 33 rows), with the three widenings the unit named, each limited to this
  owner:
  1. whole-method harnesses at sized payload types with pointer access (not
     only zero-sized whole methods and pointer-free sized capacity paths);
  2. rows outside a function of the owner, in the shared constructor that
     holds the fresh `Allocation`;
  3. local facts discharged at `core` callees (`ptr::write`,
     `copy_nonoverlapping`), not only at product callees.

  The instantiations are listed on every row, and each widening has its pins
  and a deliberate-defect control. The unit reports the rows moved; a row that
  needs anything beyond these three stays stated.
- **Vec, question 1: approved.** `instantiated-kani` may accept a contract
  whose maintained `requires` is the Vec invariant of two owners
  (`owner_valid(a, size), owner_valid(b, size)`): the invariant text is
  compared once per listed owner word, and every row is still in
  `Vec<T, P, L>` (`append_owner`, `exchanged_owners`, 9 rows).

#### Rows bound to a Kani harness contract (owner decision of 2026-12-08)

**Vec, question 3: approved as proposed.** A row bound to an actual-Rust Kani
harness contract (`kani:...`) may be `instantiated-kani` when
`scripts/owner_closure.py` finds that harness admissible: its owner comes only
from a pinned fixture helper (an arbitrary owner under the closed invariant),
it has no other assumption, it is registered in a certificate group, and the
row is in a function of the owner. `scripts/premise_status.py` gets this
acceptance path beside the Verus `requires` path, with a deliberate-defect
control for each condition. The two harnesses of `src/vec/cursor_proofs.rs`
are restated to take their owner from `closure_owner` (12 rows; the two
`Vec<u8>` suffix-guard rows and the two staging rows in a free function stay
stated). The same path is open to the `kani:` rows of other units (unit 10)
under the same conditions; a harness that starts from a concrete scenario does
not qualify.

### Unit 6 after the owner's decision on question 3, on the merged tree

Records: "Unit 6, question 3: Arc counter rows stay stated" (`dd2aa00`) and
the coordinator's merge of the VecDeque unit and the repaired `budget-compare`
control (`e339fbf`, `61b437a`). `origin/claude/busy-turing-9o50cg` at `61b437a`
is merged into this branch; the two conflicts (`docs/premise-proofs.md`,
`scripts/premise_status.py`) were append against append and both sides are
kept. The check tables of the two subsections above are of `db56365` and
`3b6358c`; the one below is of the merged tree.

**Correction.** The 9 `AtomicCount` bodies that `3b6358c` had put on the
contracts without a `requires` are back on their stated contracts
(`shared_bindings.maintained_caller` routes `LocalCount` only;
`check_total_kernels` refuses an `AtomicCount` row). 50 rows are moved against
`336ef86`, not 59: 32 `pinned-credit-induction+trust`, 8 solver-and-source-connected
(no-premise), 10 `trust-boundary`. The row table under "Applied by precedent"
is regenerated from this tree.

**The 14 stated `AtomicCount` rows and their evidence.** No disposition
depends on this evidence, and none of it is a proof over every interleaving.
Loom was not rerun in this session; the two Kani groups were (in
`verify_shared.py --kani`, below).

| Rows (`src/shared/count.rs`, `AtomicCount`) | Contract | Evidence that exists, and what it covers |
| --- | --- | --- |
| `new`, `load`, `initial_weak`, `live_count`, `external_weaks`, `take_last`, `unique`, `observed_live_word` (8) | `shared_count_credit` | Kani, every word, one thread: `atomic_core_orderings_are_valid_for_all_counts` (`unique`, `publish`, the orderings core accepts), `temporary_high_count_reports_refusal_without_resurrection_or_death` (`observed_live_word` through `upgrade` and `live_count` on a word above `MAX_COUNT`), `atomic_admission_and_release_sequential_projection`. Loom, at most 3 threads, counts reduced to 7: `uniqueness_against_downgrade_and_release`, `upgrade_against_final_release`, `concurrent_into_inner_has_one_winner`, `saturated_live_arc_upgrade_must_not_report_dead` |
| `publish` (1) | `shared_cyclic_publish` | Kani: `atomic_publication_and_retirement_distinguish_all_valid_layouts` (every layout size, one thread). Loom: `cyclic_initialization_publication`, `metered_cyclic_initialization_publishes_flag_and_payload_in_order`, `metered_cyclic_failure_keeps_escaped_weaks_dead_until_refund` |
| `buffered_clone_strong`, `clone_strong` (2) | `shared_buffered_clone_caller` | Verus: the guard test of the maintained caller for every word under its stated bound. Kani: `buffered_increment_rolls_back_exactly_its_own_credit` (every live and pending count under the stated bound), `linux_native_activation_bound_fits_strong_headroom` (the platform bound as an assumption), reduced-count `reduced_model_guard_matches_every_bounded_raw_reservation`. Loom: `simultaneous_rejected_clones_preserve_every_existing_owner`, `cloned_strong_and_weak_release_once` |
| `release` (1) | `shared_release_credit` | Kani: `atomic_admission_and_release_sequential_projection`. Loom: `last_release_acquires_previous_owner_writes`, `cloned_strong_and_weak_release_once` |
| `release_weak` (1) | `shared_last_weak` | Kani: `flagged_weak_clone_release_preserves_layout_and_lock_separation` (every credit count, with and without the flag, one thread). Loom: `weak_created_by_another_strong_owner_survives_final_retirement`, `retired_flag_and_weak_clone_race_refund_the_same_domain_once` |
| `retire` (1) | `shared_source_retirement` | Kani: `retirement_preserves_every_valid_weak_credit`, `retired_word_preserves_every_valid_allocation_size`. Loom: the two tests of `release_weak` |

The three `AtomicCount` rows that were solver-and-source-connected before this
unit (`increment`, `upgrade`, `clone_weak`: their maintained callers run the
product kernel on an arbitrary word) are unchanged.

**Checks on the merged tree** (one at a time; Rust 1.95.0, Verus 0.2026.11.02,
z3 4.16.0, Kani 0.68.0, CBMC 6.11.0):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/credit_closure.py --controls --kani --kani-controls` | 90 site keys, 32 rows; 15 of 15 harnesses, 23 of 23 covers; 16 controls refused; 8 Kani controls detected; `closed+trust` | 86 s |
| `python3 scripts/verify_shared.py --kani` | PASS: 187 bindings, model 462 verified and 0 errors, Kani 35 of 35, 2 of 2 budget, 6 of 6 reduced-count | 165 s |
| `python3 scripts/verify_shared.py --mutations` | PASS, exit 0: 34 of 34 controls detected (21 Verus, 6 of them this unit's, each 461 verified and 1 error; 13 compiled, `budget-compare` among them) | 291 s |
| `python3 scripts/verify_deque.py` (no Kani) | exit 0, "source/kernel checks passed; complete= False" (the Kani part was not requested) | 11 s |
| `python3 scripts/owner_closure.py --controls` | exit 0; Vec, Buffer, VecDeque, Scratch, BinaryHeap and ScratchBuf closed; every control detected | 96 s |
| `python3 scripts/test_verify.py` | 102 tests OK | 150 s |
| `bash scripts/verify.sh` (quick) | PASS: runner, format, tests, clippy all features and core | 164 s |

Not run: `scripts/source_certificate.py`, Loom, Miri, `verify_owner_protocol.py`,
`verify_deque.py --kani`.

**Unit counts on the merged tree** (shared bindings under `src/shared.rs` and
`src/shared/`, as before): solver-and-source-connected 13 to 21,
`trust-boundary` 0 to 10, `pinned-credit-induction+trust` 0 to 26,
premise-stated-not-proved 121 to 77, total 134. Under `src/budget*`, 6 rows
are `pinned-credit-induction+trust` and 10 stay stated.

Open: question 2 (`Allocation` as an owner).

#### Merge of unit 6 (Rc credit induction, precedent rows): coordinator verification (2026-12-08)

The unit branch `claude/i16-shared` at `81fb292` was merged in `02ecea3`
(labelled WIP). Run by the coordinator on the merged tree, one after another:

| Check | Result |
| --- | --- |
| `python3 scripts/credit_closure.py --controls --kani --kani-controls` | pass; 90 sites, 32 rows, 16 scanner controls refused, 8 Kani product-defect controls detected |
| `python3 scripts/verify_shared.py --kani` | pass, 187 bindings |
| `python3 scripts/verify_shared.py --mutations` | pass |
| `python3 scripts/test_verify.py` | 102 tests OK |
| `python3 scripts/charge_closure.py --controls` | pass |
| `python3 scripts/check_unsafe_inventory.py` | pass |
| machine code of the five product binaries against `72c1872` | same 691/834/706/645/573, different 0 |
| certificate recount (local; the fresh `shared` and credit summaries, the other summaries reused) | below |

Not run on the merged tree: `scripts/source_certificate.py`, `cargo test`,
clippy, Miri, Loom.

| Disposition | Before the merge | After |
| --- | ---: | ---: |
| `solver-and-source-connected` | 131 | 139 |
| `trust-boundary` | 5 | 15 |
| `pinned-credit-induction+trust` | 0 | 32 |
| `premise-stated-not-proved` | 807 | 757 |
| total | 1,197 | 1,197 |

The 14 Arc atomic counter rows stay stated (owner decision). The `Allocation`
owner (question 2, approved) is not in this merge; the unit is still working
on it.

## Unit 4, continued: reservation facts and the Drain guard (2026-12-08)

Authority: the owner decisions recorded above under "Unit 4 (VecDeque local
premises): decisions 2 and 3 (owner, 2026-12-08)" (commit `e339fbf`), relayed
by the coordinating session. Question 2 is approved; for question 3 the unit
was asked to draft a basis, apply it and report the draft with the rows it
moves. **The basis `instantiated-kani+guard` below is that draft: it is
reported under its own name and is pending the owner's review.** Question 4
(`try_from_std_in`) was approved later the same day ("Two trust items
approved", commit `ba35fc2`) and is applied below.

No non-proof product file changed. The only file under `src/` that changed is
the `cfg(kani)` proof file `src/deque/closure_proofs.rs` (one harness added);
`git diff 336ef86 -- src ':!src/**/*proofs.rs'` is empty, so no machine-code
comparison was needed.

### Result (the 100 deque binding rows)

| Rows | At `336ef86` | After the first step (`003a63c`) | Now |
| --- | ---: | ---: | ---: |
| `solver-and-source-connected` (`no-premise`) | 0 | 6 | 6 |
| `instantiated-kani+local` (rule A) | 0 | 40 | 48 |
| `instantiated-kani+trust` (rule C) | 0 | 0 | 5 |
| `instantiated-kani+guard` (draft) | 0 | 0 | 10 |
| `trust-boundary` (std adoption) | 0 | 0 | 1 |
| `premise-stated-not-proved` | 100 | 54 | 30 |

Same local recount as before (`target/verification/i16/deque-local/counts.py`);
`scripts/source_certificate.py` was not run.

### Question 2: the reservation result as a local fact

Six entry callers model a growth function at the point where it continues
after its reservation. Their `requires` is the closed invariant, the pairing,
the listed local facts, and for two of them rule C conjuncts:

| Contract | Rows | Local facts | Basis |
| --- | ---: | --- | --- |
| `deque_push_back_entry` | 3 | `len<cap` | rule A |
| `deque_push_front_entry` | 2 | `len<cap` | rule A |
| `deque_push_front_mut_entry` | 1 | `len<cap` (of the push it calls) | rule A |
| `deque_insert_entry` | 2 | `index<=len`, `len<cap` | rule A |
| `deque_extend_copy_entry` | 2 | `count>0`, `len+count<=cap`; trust: `raw_valid(source)`, `source.cap==count`, `same_element(source,s)`, `apart(source,s)` of the borrowed `values: &[T]` | rule C |
| `deque_resize_entry` | 3 | `len<new_len`, `new_len<=cap`; trust: the same four conjuncts of the borrowed `value: &T` | rule C, **applied by precedent**: a safe reference as the one-element case of a safe slice argument |

Discharge (`local_acceptance.check_reservation`, kind `reservation`): the one
actual-Rust Kani harness
`deque::proofs::closure::closure_reservation_establishes_the_local_facts`
(group `deque-closure`) takes an arbitrary closed owner at `T = ()`
(`closure_deque`, `Unmetered`, `LengthLimit` of every word and `Unlimited`),
runs the real reservation of each function (`grow(1, false)` under the
`len == capacity` test; `try_reserve(1)`, `try_reserve(count)`,
`try_reserve(new_len - len)` after the function's own bounds test) and asserts
the facts where the function continues, with the length unchanged. The check
pins, per fact: the reservation idiom as text of the pinned product body, the
same idiom in the harness immediately followed by the pinned assertion, the
harness in a certificate group, admissible and on a closed owner. The link
from the harness idiom to the product idiom is this text pin, not a solver
step. Instantiation, listed on every row: `T = ()` only.

### Question 3 (draft): guard induction, `instantiated-kani+guard`

**Rule text (draft).** A *guard* is a private struct that holds `&mut Owner`
of a closed owner and words of its own, and whose methods are entered from
user code or as drop glue. A contract has the basis only when
`scripts/local_acceptance.py` (`check`, `check_guard`) establishes all of:

1. *Owner.* The owner is closed in `scripts/owner_closure.py`, with the rule B
   pairing in its closure.
2. *Exact split.* The compacted maintained `requires` is exactly the accepted
   text of the owner invariant over the words of the borrowed owner (for
   Drain, the owner's length is the guard word `start`), the pairing, and one
   guard conjunct: the guard invariant, a pinned spec definition
   (`drain_guard(start,end,tail,cap,span)`: `span.wf() && start <= span.front
   && span.back <= end && end + tail <= cap`). Any other conjunct refuses it.
3. *Establishment.* The maintained caller of the guard's one constructor is
   itself accepted under rule A and its verified `ensures` contains the guard
   invariant of the words it builds (`deque_drain_entry`).
4. *Preservation.* Every maintained guard caller that can change a guard word
   takes it by `&mut` and its verified `ensures` contains the guard invariant
   of the final value. Guard words of a product state type are changed only by
   calling that type's verified product transitions in the caller (`Span::next`,
   `next_back`, `clear`, each with its own `verus_spec`).
5. *Writer set.* In the hash-pinned product file of the guard, as pinned counts
   of comment-stripped text: one struct literal of the guard; no assignment
   and no `&mut` borrow of a guard word; the state-type word used only through
   the pinned transition calls and one pinned copy; the owner's words written
   only at the pinned sites.
6. *Rows.* Every bound row is in the pinned function of its caller.
7. *Report.* Rows are reported as `instantiated-kani+guard`, counted
   separately, with the owner instantiations. A helper whose conjuncts are
   discharged only by its callers (rule A, verified callers) is reported under
   this name when one of those callers is a guard caller.

Trusted and stated with every row: the correspondence of each maintained
caller to its pinned product body is a text comparison; the private fields of
the guard are written only in its module, and the owner cannot be reached
while the guard borrows it (compiler items: privacy and the exclusive borrow);
a guard that is forgotten leaves the owner at length `start`, which the
closure harness of `drain` covers. It is an induction over maintained callers
verified for every word, not a harness on the product guard: the guard's
fields are private to `deque::iter`, and a Kani fixture for an arbitrary guard
state would need a `cfg(kani)` module inside that product file.

**Applied.**

| Contract | Rows | Product function |
| --- | ---: | --- |
| `deque_drain_next_guard` | 1 | `Drain::next` |
| `deque_drain_next_back_guard` | 1 | `Drain::next_back` |
| `deque_drain_fmt_guard` | 1 | `Debug for Drain` (a copy of the span) |
| `deque_drain_finish_guard` | 2 | `Drop for Drain` and its `Finish` guard |
| `deque_slot_caller` | 2 | the `unsafe fn slot`: 16 product calls in 14 functions, each inside the rows of an accepted caller that reaches it |
| `deque_copy_ring_caller` | 3 | the `unsafe fn copy_ring`: 9 product calls in 6 functions, likewise |

The product call tables of `slot` and `copy_ring` are pinned and compared with
the files (`deque_call_table`).

### Controls

| Control | Kind | Count |
| --- | --- | ---: |
| `verify_deque.SOLVER_CONTROLS`: a growth entry without its reservation fact, bound or source disjointness, or without its size guard; a guard invariant without its capacity or lower bound; a constructor with a wrong tail; a final move with a wrong length; a `next` that reads past the span | solver (Verus must reject) | 12 |
| `closure-deque-reservation-result` (`verify_source.py`): `grow` returns `Ok` without growing | Kani counterexample of the reservation harness | 1 |
| `test_deque_growth_and_guard_refuse_each_unsound_case`: the harness out of its group, with an assumption, with a weaker assertion or another idiom; an idiom that is not in the product body; an undischarged fact; a trust conjunct under another item; a weaker guard predicate; a constructor that does not ensure it; a caller that does not preserve it; a guard caller without it; an assigned guard word, a second literal, another span transition, an owner store in `Drain::next`; a new product call of `slot`; a helper caller that is not accepted, outside its rows or not reaching; a guard row in another method | script | 1 test |

`FOUNDATION_CONTROLS` is 189 (one new control).

### Question 4: the `try_from_std_in` row as `trust-boundary`

`deque_raw_parts_caller` now has one row (`VecDeque::try_from_std_in`) and its
`requires` is exactly `std_adopted_storage(s)`, a pinned spec (`raw_valid(s)`)
naming the item "values adopted from `std` satisfy the `std` invariants". The
record words it "a value handed over by `std`"; that is the existing item
`std-adoption` of the fixed list, so no second item was added, and the list
entry now names the Vec that std returns for a VecDeque.
`premise_status.check_trusted` accepts the item for a signature-pinned
contract only with the whole function body pinned and the std conversion
(`alloc::vec::Vec::from(source)`) and the words read from its result inside
that body. Controls: the solver control `raw_parts_without_adopted_storage`
and `test_deque_std_adoption_row_refuses_each_unsound_case` (a row in another
function or file, another item, a missing conversion pin, a wider or changed
`requires`, a changed spec, a changed product body).

### Rows left stated (30)

`deque_grow_caller` 4, `deque_append_caller` 3, `deque_split_off_caller` 3,
`deque_clone_slices_caller` 8, `deque_write_slice_caller` 2,
`deque_clone_slice_caller` 2 (the allocator item, storage of another owner, or
a caller that is not accepted; reasons in `local_acceptance.DEQUE_LEFT`),
and the 8 rows on bounded scenarios
(Send/Sync, `from_vec`, the `Retire` and `Rollback` guards).

### Run

One at a time on the final tree (after the merge of `claude/busy-turing-9o50cg`
at `ba35fc2`), same tools as the first step:

| Check | Result |
| --- | --- |
| the reservation harness alone (`cargo kani --lib --exact`, `--object-bits 10`) | verified, 28.8 s; four assertions per policy succeed and are reached, 8 covers satisfied |
| `python3 scripts/verify_deque.py --kani --mutations` | pass, 1,031 s, `complete=True`; maintained callers 471 verified and 0 errors; 9 Kani model harnesses; 61 solver controls and 18 text controls detected; 11 compiled controls detected; 100 bindings |
| `python3 scripts/verify_source.py --group deque-closure --mutations` | pass, 1,302 s; the group with the new harness, 25 of 25 controls detected (run before the merge and before the question 4 change; neither touched `src/deque*` or this group) |
| `python3 scripts/owner_closure.py --controls` | pass, 115 s; six owners closed, 26 of 26 controls detected |
| `python3 scripts/test_verify.py` | 104 tests OK (3 new for this unit) |
| `cargo fmt --all --check`, `bash scripts/verify.sh --check docs` | clean, PASS |

A first `test_verify.py` run failed one test (a fixture listing every
disposition name lacked the new one); the fixture was extended and the suite
rerun. Not run: `scripts/source_certificate.py`, the other `verify_source.py`
groups, `scripts/verify_owner_protocol.py`, `scripts/verify_shared.py` (merged
from the coordinator branch, not this unit), `cargo test`, clippy, Miri (no
non-proof Rust file changed).

## Unit 5: hash table

Stopped at the design on 2026-12-08. One row closed without a new rule; the
other 110 rows of the unit stay stated, and six decisions are put to the owner
("Decisions for the owner" below). No file under `src/` changed:
`git diff 336ef86 -- src` is empty. The Kani probes named below were run in a
scratch copy of `src/collections/hash_map/proofs.rs` and are not in the tree
(local copy: `target/verification/i16/unit5/probe-proofs.rs`).

### Rows

`scripts/hash_map_bindings.py` binds 114 rows, all in the HashMap files.
HashSet (`src/collections/hash_set*`) is a wrapper of `HashMap<T, ()>` with no
unsafe site and no metadata write (`verify_hash_set.bindings` asserts that the
scanner finds none), so it has no row. Three rows are bound to the bounded
scenario `kani:collections::hash_map::proofs::hash_set_replace_preserves_slot_class_length_and_credit`
and belong to unit 10. The unit has 111 rows in 19 contracts.

| Contract | Rows | Maintained `requires` | What the rows also rest on |
| --- | ---: | --- | --- |
| `hash_layout_ranges` | 22 | `data == buckets * size`, `data <= offset`, `width == 16`, `index < buckets`, `offset + buckets + width <= isize::MAX` | a general lemma; none of its 22 sites computes these words (below) |
| `hash_probe_caller` | 17 | `table_shape(mask)` | the control span behind `ctrl` (storage pairing); 15 rows are the group kernels of `group.rs`, which take a raw pointer |
| `hash_slot_caller` | 16 | `layout_align(alignment)`, `table_shape(mask)`, `index <= mask` | where `index` comes from: a probe, a scan, or the field of an entry |
| `hash_allocation_caller` | 10 | `layout_align(alignment)`, `table_shape(mask)` | `ctrl - offset` is the live allocation of the admitted layout; `Free::drop` also needs its charge |
| `hash_retire_caller` | 10 | `table_shape(mask)`, `index <= mask`, `len >= 1` | the retired slot is FULL and counted in `len` |
| `hash_set_control_caller` | 5 | `table_shape(mask)`, `index <= mask` | where `index` comes from |
| `hash_erase_caller` | 5 | `table_shape(mask)`, `index <= mask`, `len >= 1`, `len + growth <= mask` | the erased slot is FULL and counted in `len` |
| `hash_insert_at_caller` | 5 | `table_shape(mask)`, `deleted >= 0`, `len + growth + deleted == capacity_of(mask)`, `empty ==> growth > 0`, `!empty ==> deleted > 0` | `deleted` is the number of tombstones among the control bytes |
| `hash_clear_run_caller` | 3 | `table_shape(mask)`, `mask >= 15` | `Clear::run` also runs on tables of 4 and 8 buckets, where it relies on EMPTY padding |
| `hash_clone_caller` | 3 | `layout_align(alignment)`, `table_shape(mask)` | the FULL count of the source is at most its capacity (an early `return` in the model) |
| `hash_physical_duplicates` | 3 | pairwise distinct indices | also `hash_slot_caller` |
| `hash_allocate_caller` | 2 | `layout_align(alignment)`, `buckets >= 4`, `buckets` a power of two | the callers' bucket count; the allocator |
| `hash_rehash_pending` | 2 | `pending > 0`, `pending + full == len` | also the slot, control, distance and growth callers (`len <= capacity_of(mask)`) |
| `hash_reset_caller` | 2 | `layout_align(alignment)`, `table_shape(mask)` | the control span behind `ctrl` |
| `hash_resize_caller` | 2 | two `table_shape`, `index <= source`, `target <= destination` | where the scan index and the vacant target come from |
| `hash_find_insert_caller` | 1 | `table_shape(mask)` | the control span behind `ctrl` |
| `hash_scan_caller` | 1 | `table_shape(mask)` | `Scan` holds copies of `ctrl` and `mask` of a table that is still live |
| `hash_neon_mask_octet` | 1 | each lane is masked to its own bit | the NEON intrinsics (aarch64 only; not compiled under Kani) |
| `hash_neon_nibble_pair` | 1 | each comparison byte is `0x00` or `0xff` | the NEON intrinsics |

The helper lemmas of the model (`hash_slot_index`, `hash_control_index`,
`hash_group_index`, `hash_controls_index`) conclude a range only for every
`t` with `hash_table(t, mask)`: `raw_valid` of the slot array and of the
control array of `mask + 17` bytes. That a live table of this mask is such a
`hash_table` is the storage premise of every position row. It is written as
the hypothesis of a `forall`, not as a `requires`.

### The raw-table invariant

In the words the maintained functions use, with `buckets = mask + 1` for a
nonempty table and `C = capacity_of(mask)`:

| # | Conjunct | Over |
| --- | --- | --- |
| I1 | `mask == 0`, or `table_shape(mask)`: `mask >= 3`, `(mask + 1) & mask == 0`, `mask < usize::MAX / 2 - 16` | the word `mask` |
| I2 | `mask == 0` implies `len == 0` and `growth == 0` | words |
| I3 | for a nonempty table, `ctrl - offset` is the start of one live allocation of exactly `checked_layout(size_of::<(K, V)>(), align_of::<(K, V)>(), buckets)`, where `offset` is the second result of that call; for an empty table `ctrl` is dangling and never read | `ctrl`, the allocator |
| I4 | every control byte `i < buckets` is `EMPTY` (`0xff`), `DELETED` (`0x80`) or a tag below `0x80`; byte `mirror(i, buckets)` equals byte `i`; in a table of 4 or 8 buckets the bytes `buckets..16` are `EMPTY` | `buckets + 16` bytes on the heap |
| I5 | `len` is the number of tag bytes among `0..buckets`; `len + growth + deleted == C`, with `deleted` the number of `DELETED` bytes among `0..buckets` | words and heap |
| I6 | slot `i` holds an initialized pair exactly when byte `i` is a tag | heap, ownership |

I5 is the credit of `hash_insert_at_caller`; `len >= 1` at a retired or erased
slot, `len + growth <= mask` and `len <= capacity_of(mask)` follow from I4 and
I5. The owning iterators relax I5 on purpose: for a pair type without drop
glue, `IntoIter::next` and `Drain::next` read a slot without clearing its tag
or decrementing `len` (`src/collections/hash_map/iter.rs`, "No-drop consumers
own only the unvisited Scan frontier"); their tables are freed or reset
afterwards.

Unlike Vec, VecDeque, Buffer and Scratch, the invariant is not over words
alone. I4 to I6 are over the heap, and a table of zero-sized pairs still
allocates and reads its control bytes, so no instantiation makes the storage
vanish.

### Constructors and writers of the table words

`RawTable` has four words, all `pub(crate)`: `ctrl`, `mask`, `len`, `growth`.
From the scanner inventory (`state_sites` on `hash_map.rs`, `entry.rs`,
`geometry.rs`, `group.rs`, `iter.rs` and `raw.rs`; 339 rows) and the unsafe
inventory:

| Kind | Site | Words |
| --- | --- | --- |
| literal | `RawTable::empty` (`raw.rs:82`) | all four, zero and dangling |
| literal | `RawTable::allocate` (`raw.rs:104`), after `storage::allocate` and `write_bytes(EMPTY)` over `buckets + 16` bytes | `ctrl`, `mask = buckets - 1`, `len = 0`, `growth = capacity_for(mask)` |
| literal | `RawTable::try_clone_copy` (`raw.rs:147`), after `storage::allocate` and a byte copy of the whole source allocation | `ctrl`, and the source's `mask`, `len`, `growth` |
| store | `insert_at` (`raw.rs:348`, `353`) | `growth - 1` when the slot was `EMPTY`; `len + 1` |
| store | `erase` (`raw.rs:367`, `371`) | `growth + 1` when the slot becomes `EMPTY`; `len - 1` |
| store | `clear` (`raw.rs:383`, `384`) | `len = 0`, `growth = capacity_for(mask)` |
| store | `rehash` (`raw.rs:446`) | `growth = capacity_for(mask) - len` |
| store | `Clear::run` (`raw.rs:481`, `496`, `503`, `514`) | `len - 1` per retired slot; `growth` at the end |
| store | `HashMap::resize` (`hash_map.rs:353`, `354`) | `len` and `growth` of the destination |
| store | `HashMap::try_clone` (`hash_map.rs:528`, `533`, `546`) | `len + 1` per cloned pair; `growth` twice |
| store | `IntoIter::next`, `fold`; `Drain::next`, `fold` (`iter.rs:221`, `235`, `383`, `397`) | `len - 1`, only for pairs with drop glue |
| whole table | `HashMap::try_clone` (`hash_map.rs:514`, `519`): `result.table = ..` | from `try_clone_copy` and `allocate` |
| whole table | `mem::swap(&mut self.table, &mut destination.table)` in `resize` (`hash_map.rs:357`); `mem::swap` in `Restore::drop` (`iter.rs:418`) | two whole tables exchanged |
| whole table | `mem::replace(.., RawTable::empty())` in `HashMap::drop`, `IntoIter::drop`, `Drain::new` and at `iter.rs:597` | a table moved out, an empty one left |
| whole table | `ptr::read(&source.table)` in `into_iter` (`iter.rs:269`) | a table moved out of a `ManuallyDrop` |
| holder literal | `HashMap` (2), `raw::Storage` (1), `raw::Owner` (2), `IntoIter` (2), `Drain` (1), `Clear` (2, `&mut RawTable`) | hold a table |
| copy of words | `Scan::new` (`iter.rs:16`) | `ctrl`, `mask` and `len` (as `remaining`) of a borrowed table |
| calls of `allocate` | `try_with_capacity_and_hasher_in` (`buckets_for(capacity)?`), `resize` (its argument), `try_clone` (`self.table.buckets()`) | the bucket count |

The control bytes are written by `write_bytes` in `allocate`, `clear` and
`Clear::run`, by `set_control` (called from `insert_at`, `erase`, `rehash`,
`Clear::run`, `resize`, `try_clone`, `IntoIter` and `Drain`), and by the two
byte copies of `try_clone_copy` and `try_clone`. They are unsafe blocks of the
unsafe inventory, not rows of the state scanner.

### What the approved bases require, and where they stop

`instantiated-kani` and rules A and C need an owner that `scripts/owner_closure.py`
closes: every constructor establishes the invariant and every writer preserves
it, by actual-Rust Kani harnesses over every machine word at the named
instantiation, each from an arbitrary owner that satisfies only the invariant.

1. **The content conjuncts (I4, I5, I6) have no every-word closure.** The
   stores of `len` and `growth` use wrapping arithmetic. Under I1 and I2
   alone, `insert_at` on an `EMPTY` slot with `growth == 0` wraps `growth`,
   and `insert_at` on a `DELETED` slot breaks any bound on `len + growth`.
   What rules these out is the tombstone count of I5 together with the guard
   of `prepare_insert_at`, so no bound on `len` or `growth` is inductive
   without I4 and I5. An arbitrary owner that satisfies I4 and I5 is a heap
   object of `mask + 17` bytes for an arbitrary `mask`, with a count over all
   of its bytes. A Kani harness cannot assume that for a symbolic size; it can
   for a fixed bucket count. The approved basis names instantiations of the
   element type and requires every machine word of the owner words; a fixed
   set of bucket counts is a bounded instantiation of the word `mask`, which
   the basis does not admit and which AGENTS.md forbids presenting as the
   same thing. Rows that need I4 to I6: the 10 of `hash_retire_caller`, 5 of
   `hash_erase_caller`, 5 of `hash_insert_at_caller`, 3 of
   `hash_clear_run_caller`, 3 of `hash_clone_caller`, 2 of
   `hash_rehash_pending`, 2 of `hash_resize_caller`, and the rows of
   `hash_slot_caller` (16), `hash_set_control_caller` (5) and
   `hash_physical_duplicates` (3) whose index comes from a scan of a small
   table or from an entry.

   Probe (not a proof of the invariant; one transition, three bucket counts):
   a fixture builds `RawTable<(), ()>` of `N` buckets with every control
   content that satisfies I4 and I5 (each byte chosen through `set_control`,
   `len` and `growth` set from the counts), runs either `find` and `erase` or
   `find_insert` and `insert_at` under the guard of `prepare_insert_at`, and
   asserts I4 and I5 again. Verified at `N = 4` (24.1 s), `N = 16` (42.2 s)
   and `N = 32` (217.6 s), `--object-bits 12`, unwind 18, 18 and 34.

2. **The storage pairing of a table is not the pairing of rule B.** Rule B
   pairs an owner's pointer with `layout::array::<T>(cap)`, or with the
   dangling pointer when `cap == 0` or `T` is zero-sized. A table's `ctrl`
   points `offset` bytes into one allocation that holds the slot array and
   the control bytes (I3), and it is a real allocation at a zero-sized pair
   type. Every position contract needs it (`hash_table(t, mask)` above).
   Stating I3 as a `paired_table` text with its own lemma would be a wider
   rule B.

3. **The shape conjuncts (I1, I2) could close for every word, for few rows.**
   I1 and I2 do not depend on the control contents. Probe: `RawTable::<(), ()>::allocate(buckets_for(capacity)?, ..)`
   for every `capacity` verifies I1 on the real allocation and the real
   `write_bytes` in 2.2 s, with covers satisfied for masks above `2^50`,
   `2^52` and `2^60`. The other writers are whole methods with loops over the
   control bytes whose trip count is `mask / 16 + 1` or `buckets`: the probe
   loops of `find`, `find_insert` and `vacant`, `Scan::fill_group`, the scan
   loop of `resize`, the two loops of `Clear::run`, the two of `rehash` and
   the loop of `try_clone`. Each needs a `cfg(kani)` loop contract on a
   product loop that reads a heap object of symbolic size (the mechanism is
   approved; its feasibility here is not established, and the Scratch attempt
   with `kani::loop_modifies` stopped). With I1 to I3 closed, the contracts
   whose `requires` is the shape alone and whose rows are in `RawTable`
   methods are `hash_find_insert_caller` (1 row) and the two `RawTable` rows
   of `hash_probe_caller`; each has its `mask == 0` or `len == 0` guard inside
   the function, so each maintained caller would have to be restated with
   that guard. The 15 kernel rows of `hash_probe_caller` are in free
   functions of `group.rs` that are also called from `erase`, `Clear::run`
   and `Scan::fill_group`, whose contracts need I4 and I5; under rule A they
   do not move before those do. `hash_allocation_caller` needs I3 and, at
   `Free::drop`, the charge of the allocation, which
   `pinned-ownership-induction` covers for the Box and Vec owners only.

4. **Verus on the product source.** `direct-source` and `state-invariant` are
   not available: `RawTable` holds a `NonNull`, which Verus does not verify.

So the approved bases, exactly as defined, do not close the table owner. The
long harness work was not started.

### Closed: the literal of `RawTable::empty`

The literal row of `RawTable::empty` (`src/collections/hash_map/raw.rs:85`,
`metadata_init`) was bound to `hash_layout_ranges` by the default of the
binding script. Its site states no premise: it is the table without an
allocation. It is rebound, as `Buffer::new` is bound to `empty_buffer` and
`Vec`'s empty constructors to `empty_owner`:

| Part | Where | Text |
| --- | --- | --- |
| contract | `tools/memory-proof/hash-map.verus.rs`, `hash_empty_owner` | no `requires`; `ensures out.0 == 0, out.1 == 0, out.2 == 0, out.1 + out.2 == capacity_of(out.0)` for `(mask, len, growth)`; the body calls `hash_buckets(mask)` and the product `raw::capacity_for(mask)` and asserts both are 0 |
| binding | `scripts/hash_map_bindings.py`, `RAW[('empty', 'metadata_init', 'RawTable')]` | the one literal row |
| pins | `hash_map_bindings.py`, `PRODUCT['empty']` and `CALLERS['hash_empty_owner']` | the whole literal `Self{ctrl:NonNull::dangling(),mask:0,len:Checked::new(0),growth:Checked::new(0),marker:PhantomData,}`; the two calls and the returned words of the maintained function |
| basis | `scripts/premise_status.py`, `ESTABLISHED` | `no-premise`, reported as `solver-and-source-connected` |

Controls (`scripts/verify_hash_map.py`):

| Control | Change | Expected |
| --- | --- | --- |
| `empty_owner_with_credit` (solver) | the maintained function returns `(mask, 0, 1)` | Verus rejects it |
| `empty-literal-mask` (text) | the product literal has `mask: 3` (compiles) | the correspondence check refuses it |
| `empty-literal-credit` (text) | the product literal has `growth: Checked::new(1)` (compiles) | the correspondence check refuses it |

No file under `src/` changed, so no machine-code comparison was needed.

### Left stated

| Group | Rows | Reason |
| --- | ---: | --- |
| credit and retirement: `hash_insert_at_caller`, `hash_erase_caller`, `hash_retire_caller`, `hash_rehash_pending`, `hash_clear_run_caller`, `hash_clone_caller`, `hash_resize_caller` | 30 | need I4 and I5 (point 1); `hash_clear_run_caller` also requires `mask >= 15` while its rows run for 4 and 8 buckets |
| positions: `hash_slot_caller`, `hash_set_control_caller`, `hash_physical_duplicates` | 24 | `index <= mask` comes from a probe (words only), from a scan (I4 for small tables) or from an entry field; all need I3 (point 2). The two rows of the public `unsafe fn get_disjoint_unchecked_mut` also rest on `hash_slot_caller`, so they are not the caller's promise alone |
| shape: `hash_probe_caller`, `hash_find_insert_caller`, `hash_scan_caller`, `hash_reset_caller`, `hash_allocate_caller`, `hash_allocation_caller` | 33 | need the owner closed on I1 to I3 (points 2 and 3) |
| `hash_neon_mask_octet`, `hash_neon_nibble_pair` | 2 | the lane values of the NEON comparison and mask intrinsics; aarch64 only and excluded from Kani by `cfg`; decision 3 |
| `hash_layout_ranges`: entropy | 7 | the unsafe blocks of `sys_getrandom`, `read_urandom` (3) and `os_seed` (3) in `entropy.rs` call the operating system (`getrandom`, `open`, `read`, `close`, `ProcessPrng`, `arc4random_buf`, and the like) with a live buffer; the premise is that these calls behave as documented, which is not an item of the fixed trust list; decision 4 |
| `hash_layout_ranges`: `unsafe impl Send`/`Sync` | 12 | `HashMap`, `Iter`, `IterMut`, `IntoIter`, `Drain`, `ExtractIf`; the premise is ownership (I6 and the borrow each iterator holds), not a numeric fact; the bound lemma does not speak about it; decision 5 |
| `hash_layout_ranges`: `Vacancy::load` (`unsafe fn`), `HashMap::into_iter` | 2 | sixteen readable control bytes from the callers (as the group kernels); a table and a policy moved once out of a `ManuallyDrop`; decision 5 |

### Decisions for the owner

1. **Content invariant at fixed bucket counts.** May the table owner be
   closed on I1 to I5 by actual-Rust Kani at named bucket counts (4, 8, 16
   and 32), over every control content and every `len` and `growth` word
   that satisfy the invariant, at the pair type `((), ())`, and reported
   under a new name (for example `instantiated-kani@buckets`) with the bucket
   counts listed with each row? It would be a new basis: it is not every
   machine word of `mask`. It is what the 30 credit and retirement rows and
   most of the 24 position rows need. If not, they stay stated.
2. **Storage pairing of a table.** May rule B be extended by the pairing I3
   (`ctrl - offset` is the allocation of `checked_layout(size, align, buckets)`),
   with its own model text and lemma deriving `hash_table(t, mask)` from the
   allocator item, as `paired_storage` derives `raw_valid`? Without it no
   position row moves under any closure.
3. **NEON lanes.** May `hash_neon_mask_octet` and `hash_neon_nibble_pair`
   (2 rows) be `trust-boundary` under the item "the compiler, `core` and
   `alloc` behave as documented", with the calls of `neon_mask` and
   `neon_nibbles` pinned to arguments that are comparison results?
4. **Operating-system calls.** May the fixed trust list get the item "the
   operating system and the C library calls of the entropy source behave as
   documented", and the 7 entropy rows be rebound from `hash_layout_ranges`
   to a contract of their own with that basis?
5. **Auto-trait and move rows.** Which contract and basis should the 12
   `unsafe impl Send`/`Sync` rows, the `Vacancy::load` row and the
   `into_iter` row have? They are bound to `hash_layout_ranges` by default
   and none computes its words.
6. **Every-word shape closure.** With decision 2 approved, should the
   closure of I1 to I3 for every word be attempted (about ten `cfg(kani)`
   loop contracts on product loops, each with the machine-code check), for
   the 3 `RawTable` rows of `hash_find_insert_caller` and `hash_probe_caller`
   and, with a charge decision for `Free::drop`, the rows of
   `hash_allocation_caller`?

### Observations on the existing bindings

Recorded, not changed:

- `hash_layout_ranges` is the default contract of the binding script. Of its
  22 rows, 21 are sites that compute none of its words (table above).
- `hash_clear_run_caller` requires `mask >= 15`; its three rows are in
  `Clear::run`, which also runs for 4 and 8 buckets. The model comments say
  that smaller tables rely on EMPTY padding (I4).
- `hash_clone_caller` returns early when `len > capacity`, where the product
  computes `sub(capacity_for(mask), result.len())` without that guard
  (`hash_map.rs:533`) and then overwrites `growth` with the source's when
  the table is nonempty. The early return stands for the premise that the
  FULL count of the source is at most its capacity (I5).

### Run

On this tree (2026-12-08; Rust 1.95.0, Kani 0.68.0 with CBMC 6.11, Verus
0.2026.11.02, z3 4.16.0), one at a time:

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/verify_hash_map.py` (the new function alone in the composition first) | pass; maintained callers and lemmas 474 verified, 0 errors (473 on the tree before) | 23 s |
| `python3 scripts/verify_hash_map.py --kani --mutations` | pass, `complete=True`; 474 verified, 0 errors; 7 of 7 Kani harnesses; 52 controls detected (27 weakened callers and 1 lemma rejected by Verus, 4 changed product kernels rejected by Verus, 17 text comparisons, 2 Kani counterexamples, 1 compiler control), the three new ones among them; 114 bindings | 14 min 20 s |
| `python3 scripts/test_verify.py` | 98 tests OK | 3 min 34 s |
| `cargo fmt --all --check` | OK | under 1 s |
| `cargo clippy --lib --locked --offline -- -D warnings` (default; `--all-features`) | OK; OK | 3 s; 3 s |
| `cargo test --locked --offline` (default; `--all-features`) | 451 and 463 passed, 0 failed | 40 s; 39 s |
| Kani probes (scratch copy, not in the tree): allocation for every capacity; I4 and I5 across one erase or insert at 4, 16 and 32 buckets | verified; 2.2 s; 24.1 s, 42.2 s, 217.6 s | |

Not run: `scripts/verify_hash_set.py` (its inputs did not change in content
it checks: no HashSet file and no product file changed), Miri, the link
profiles, and `bash scripts/verify.sh` as a whole.

`scripts/source_certificate.py` (the full campaign) was not run: it reruns
every area and the four link profiles. The counts below are the certificate's
own `disposition` on the 114 hash rows of `hash_map_bindings.check()`, with the
verified set taken from the hash summary of the run above.

### Row counts

| Disposition (hash rows) | Before | After |
| --- | ---: | ---: |
| `solver-and-source-connected` | 0 | 1 |
| `premise-stated-not-proved` | 114 | 113 |
| total | 114 | 114 |

The 113 are the 110 rows of this unit and the 3 rows of the unit 10 scenario.
Certificate total, by the recount of the previous subsections: 853 stated
before, 852 after; 1,197 rows.

### Decision 4 applied: the entropy rows as `trust-boundary` (owner decision of 2026-12-08)

The owner approved question 4 ("Two trust items approved (owner decisions of
2026-12-08)" above). The fixed trust list has the new item "the operating
system and C library calls of the entropy source behave as documented"
("Trust boundary" section; `premise_status.TRUST_BOUNDARY_ITEMS`, key
`entropy-source`, in those words). Questions 1, 2, 3, 5 and 6 are not decided;
their rows stay stated and nothing was done on them. The branch was first
merged with `origin/claude/busy-turing-9o50cg` at `ba35fc2`.

The 7 unsafe blocks of `src/collections/hash_map/entropy.rs` are rebound from
`hash_layout_ranges` to a contract of their own:

| Part | Where | Text |
| --- | --- | --- |
| contract | `tools/memory-proof/hash-map.verus.rs`, `hash_entropy_caller` | `requires entropy_source_contract(length, written)`, the one item: a call that reports a byte count has written at most `length` bytes (`written <= length`); it models `usize::try_from(written)` and ensures a returned count is at most `length` |
| basis | `premise_status.TRUST_BOUNDARY['hash_entropy_caller'] = 'entropy-source'`, `TRUST_TEXT` | the `requires` is exactly that one conjunct and the spec text is pinned (`check_trusted`) |
| binding | `scripts/hash_map_bindings.py`, `check()` | every scanner row of `entropy.rs`; a row that is not an unsafe block of `sys_getrandom`, `read_urandom` or `os_seed` fails the binding |
| pins | `hash_map_bindings.ENTROPY_CALLS`, `entropy_calls` | each of the 7 blocks is exactly one call, on the pointer and length of one safe buffer, a static path, or the descriptor `open` returned; the file has no other unsafe block |

The pinned blocks (comments and whitespace removed):

| Function | Block |
| --- | --- |
| `sys_getrandom` | `unsafe{getrandom(buffer.as_mut_ptr().cast(),buffer.len(),flags)}` |
| `read_urandom` | `unsafe{open(c"/dev/urandom".as_ptr(),O_RDONLY\|O_CLOEXEC)}`, `unsafe{read(fd,rest.as_mut_ptr().cast(),rest.len())}`, `unsafe{close(fd)}` |
| `os_seed` (Windows) | `unsafe{ProcessPrng(bytes.as_mut_ptr(),bytes.len())}` |
| `os_seed` (Apple) | `unsafe{CCRandomGenerateBytes(bytes.as_mut_ptr().cast(),bytes.len())}` |
| `os_seed` (BSD family, Haiku, illumos, Solaris) | `unsafe{arc4random_buf(bytes.as_mut_ptr().cast(),bytes.len())}` |

`check_trusted` handles this contract through a `calls` entry: its rows are
the pinned call blocks of one file instead of the body of one public
`unsafe fn`. A row gets the basis only when it is an unsafe block of that
file, outside any impl, in one of the three functions.

What the basis does not state: that the library passes the right buffer is
held by the text pins (pointer and length come from the same safe slice or
array), not by a solver; the pins are of the source text, as for every
trust-boundary row. The scanner reads every `cfg` variant, so the Windows,
Apple and BSD blocks are bound although this host compiles only the Linux
ones.

Controls:

| Control | Change | Result |
| --- | --- | --- |
| `entropy-length-past-buffer` (`verify_hash_map.py`, text; compiles) | `getrandom` is given `buffer.len() + 1` | the correspondence check refuses it |
| `entropy_count_unchecked` (`verify_hash_map.py`, solver) | the maintained function accepts `written == -1` as a count | Verus rejects it |
| `test_verify.py` (`check_trusted`) | the same call change; a second `unsafe { close(fd) }`; an extra conjunct beside the item; a weakened spec; rows in another function, file, kind or impl | each refused |

No file under `src/` changed (`git diff 336ef86 -- src` is empty), so no
machine-code comparison was needed.

**Checks** (2026-12-08, the merged tree, one at a time):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/verify_hash_map.py` | pass; 475 verified, 0 errors (474 before) | 1 min 37 s |
| `python3 scripts/verify_hash_map.py --kani --mutations` (this step alone, before the NEON step) | pass, `complete=True`; 475 verified, 0 errors; 7 of 7 Kani harnesses; 54 controls detected, `entropy-length-past-buffer` and `entropy_count_unchecked` among them | 15 min 49 s |

The checks of the final tree are under "Final checks and counts" below.

**Row counts** (`premise_status.disposition` on the 114 hash rows, with the
verified set of the hash summary of that run):

| Disposition (hash rows) | At `336ef86` | After the `empty` row | After decision 4 |
| --- | ---: | ---: | ---: |
| `solver-and-source-connected` | 0 | 1 | 1 |
| `trust-boundary` | 0 | 0 | 7 |
| `premise-stated-not-proved` | 114 | 113 | 106 |
| total | 114 | 114 | 114 |

Of the 106, 103 are rows of this unit and 3 are the unit 10 scenario.
`hash_layout_ranges` now binds 14 rows: the 12 `unsafe impl` rows,
`Vacancy::load` and `into_iter` (question 5).

### Decision 3 applied: the NEON rows as `trust-boundary` (owner decision of 2026-12-08)

The owner approved question 3 ("NEON lane values and the `Send`/`Sync` rows
(owner decisions of 2026-12-08)" above). `hash_neon_mask_octet` and
`hash_neon_nibble_pair` (2 rows, `src/collections/hash_map/group.rs`) are
`trust-boundary` under the existing item "the compiler, `core` and `alloc`
behave as documented" (`core-semantics`).

| Part | Where | Text |
| --- | --- | --- |
| contracts | `tools/memory-proof/hash-map.verus.rs` | the `requires` of each lemma is one named spec, the item: `neon_weighted_octet(a,..,h)` (each lane of an octet is within its own weight bit after `vandq_u8` with the weights) and `neon_comparison_pair(lo, hi)` (each lane of a comparison result is `0x00` or `0xff`). The conclusions are unchanged and proved by `bit_vector` |
| basis | `premise_status.TRUST_BOUNDARY`, `TRUST_TEXT` | both `core-semantics`; the one-conjunct `requires` and the spec text are pinned (`check_trusted`, with a reader for `proof fn`) |
| pins | `hash_map_bindings.NEON_BODIES`, `NEON_CALLS`, `neon_calls` | the whole bodies of `neon_mask` (the weights `1, 2, .., 128`, `vandq_u8`, the two `vaddv_u8`) and `neon_nibbles` (`vshrn_n_u16::<4>`); the two calls of `neon_mask`, with `vceqq_u8(..)` and `vcltzq_s8(..)` as their argument; the one call of `neon_nibbles`, on `vcltzq_s8(vld1q_s8(ptr.cast()))`; no other use of either function |

The rows are compiled only for aarch64 with NEON and are excluded from Kani
and Miri by `cfg`; nothing on this host executes them. The text pins are
compared on every host.

Controls:

| Control | Change | Result |
| --- | --- | --- |
| `neon-weights` (`verify_hash_map.py`, text; compiles) | the last weight is 129 | the correspondence check refuses it |
| `neon-nibble-argument` (text; compiles) | `neon_nibbles` is given the loaded bytes instead of a comparison | refused |
| `neon_pair_not_a_comparison`, `neon_octet_unweighted` (solver) | the spec admits a lane of 254; the first lane is masked with 3 | Verus rejects each |
| `test_verify.py` (`check_trusted`) | the two text changes; a third call of `neon_nibbles`; an extra conjunct; a weakened spec; a row of the other function or contract | each refused |

### `Send`/`Sync` rows: rebinding (owner direction of 2026-12-08)

The 12 `unsafe impl Send`/`Sync` rows of the hash table and the unsafe block
of `HashMap::into_iter` are rebound from `hash_layout_ranges` to the new
contract `hash_auto_trait_owner` (`tools/memory-proof/hash-map.verus.rs`). It
states their premise in the model's words: every slot a value reaches through
its raw pointer is granted by what the type states it owns or borrows
(`reach.subset_of(granted)`). The lemma is verified; its premise has no basis
and the 13 rows stay `premise-stated-not-proved`. `into_iter` moves the table
and the policy once out of a `ManuallyDrop`; that is the same ownership
statement (the moved-out table is the only owner afterwards).

The `unsafe fn` row of `Vacancy::load` is rebound to `hash_probe_caller`,
which already binds its unsafe block and the other group kernels (sixteen
readable control bytes from the caller); it stays stated.

`hash_layout_ranges` now binds no row.

Rows of the other units, not rebound here (their sessions own the binding
scripts): the 30 `unsafe impl` lines listed in the table below under
`boxed.rs`, `boxed/slice.rs`, `btree_map*`, `deque.rs`, `shared.rs`,
`string/edit.rs` and `vec.rs`.

### Draft rule: auto-trait shadow

Status: direction approved by the owner on 2026-12-08; rule text awaiting
owner confirmation. No row has this basis.

**The premise of an `unsafe impl Send` or `Sync`.** For every instantiation
that meets the impl's bounds, moving the value to another thread (`Send`) or
sharing `&value` between threads (`Sync`) is free of data races. It has two
parts:

- *(E) equivalence.* If each raw pointer field is read as what it stands for
  (the owner of named element types, a shared borrow, an exclusive borrow, or
  a counted share), the impl's bounds imply what the compiler derives for a
  type with those fields.
- *(M) meaning.* The raw pointer is used only as that owner or borrow: nothing
  else reaches what it points to except as the reading allows, and no `&self`
  method writes through it without synchronization.

(E) is a statement about types and bounds; the compiler can decide it for
every type at once. (M) is the ownership invariant of the type.

**Candidate (evaluated): shadow types.**

1. *Shadow.* For each type with such an impl, a compile-only shadow struct
   (in a test crate; nothing in the product) with the same fields in the same
   order. Every field type is identical except those of a pinned replacement
   table: a raw pointer becomes the owner of the element types it stands for
   (`Box<T>`, `Box<[(K, V)]>`), `&'a X`, `&'a mut X`, or `std::sync::Arc<X>`;
   a nested library holder (`RawTable`, `Scan`, `Cursor`, `State`,
   `BorrowState`) becomes its own shadow.
2. *Field pin.* The scanner compares the product struct's field list (names
   and types) with a pinned text, and the shadow's field list with the same
   text under the replacement table. A new field, a changed type or a changed
   replacement refuses the row.
3. *Compiler check, for every type.* A generic function whose `where` clause
   is the impl's bounds, text-pinned from the impl, asserts that the shadow is
   `Send` (or `Sync`). It compiles only if the bounds imply the shadow's auto
   trait for all type arguments. This is not an instantiation.
4. *Non-vacuity.* For each bound of the impl, a compile-fail case: without
   it the assertion does not compile. A bound the shadow does not need is
   listed as conservative with its case expected to compile (`P` on the hash
   `Drain`, `F: Sync` on the two `ExtractIf`).
5. *Meaning pins.* Per replacement: for an owner, the type is a closed owner
   or wrapper of `scripts/owner_closure.py` and the pointer field is private;
   for `&'a mut X` or `&'a X`, every constructor of the type takes that borrow
   of the source (pinned signatures) and the marker carries `'a`; for a type
   parameter left out of the bounds (`S` on the hash `Drain` and `ExtractIf`),
   a scanner pin that the type reaches its `map` field only as `.table`.
6. *Controls.* A field added to a product struct; a bound removed from an
   impl (the positive assertion stops compiling); a replacement changed from
   owner to borrow; a shadow field that diverges; an access to `map.hasher`
   added to `Drain`.

**What it establishes and what stays trusted.** Items 1 to 4 establish (E) by
the compiler for every type argument, under the trust item "the compiler,
`core` and `alloc` behave as documented" (auto-trait derivation and the
`Send`/`Sync` impls of `Box`, references and `Arc`). They do not establish
(M). Item 5 pins where each reading comes from, but that the pointer is the
only path to what it names, and that no `&self` method writes through it,
is not proved by any of it. Evidence beside it, none for every input: the
owner closures (words only); Miri with strict provenance and with tree
borrows on the test suites (aliasing on executed paths; it runs no test aimed
at threads); Loom for the shared counters only
(`tools/shared-loom/tests/concurrent.rs`, `headroom.rs`); the existing
`tests/auto_traits.rs`. A check that could be built for the `&self` part:
the `memory` scanner lists the write operations of each function, and a pin
could require that no method with a `&self` receiver of these types has one;
it does not exist yet.

**Where the candidate does not apply as stated.**

| Case | Impls | Why | What it would need |
| --- | --- | --- | --- |
| a type parameter without a bound | hash `Drain`, `ExtractIf` (4): `S` | the literal shadow `&'a mut HashMap<K, V, S, P>` needs `S: Send` or `S: Sync`; the impls are weaker on purpose | a shadow of the table alone and the access pin of item 5; the pin is a text check |
| the marker is not the right reading | B-tree and hash `IterMut` `Send` (2) | the marker `PhantomData<(&'a K, &'a mut V)>` is itself a field that needs `K: Sync`; the impl has `K: Send`, the bound of `&'a mut (K, V)`. A shadow that keeps the marker does not compile under the impl's bounds (probe below) | the replacement table also replaces the marker; the shadow is the exclusive borrow of the table, declared per impl and pinned to the `&'a mut self` constructor. The pin is weaker here: "same fields" no longer holds for the marker |
| shared ownership | `Strong`, `Weak` over `AtomicCount` (4) | the shadow is `Arc`, so (E) holds, but (M) is the counter protocol, not uniqueness | unit 6's basis for the counters; Loom is evidence, not a proof |
| a pointer that is an index, not a borrow | hash `IntoIter` (`scan.ctrl` aliases `table.ctrl`), B-tree `IntoIter` (ownership only through `Cursor`) | two fields name one allocation | the shadow has one owner; the second pointer is replaced by a plain index |
| interior mutability | none of the 42 structs holds a `Cell`, `UnsafeCell` or atomic directly | a policy `P` may be `&Budget` over a `Cell`; the `P` bounds carry it | nothing beyond the bound; the shadow keeps `P` as a field |
| variance and drop check | all | `PhantomData` markers also fix variance and drop check, which auto traits do not see | out of the rule; not a `Send`/`Sync` premise |
| guards | none of the 42 is a guard with a thread-affine resource | | |

**Alternatives compared.**

| Approach | Establishes | Does not | Cost |
| --- | --- | --- | --- |
| shadow types (above) | (E) for every type argument, by the compiler | (M) | test-only code, a field scanner pin per type; no product change |
| parity with the `std` counterpart (`tests/auto_traits.rs`, existing) | the same `Send`/`Sync` answers as the `std` type at four marker types per parameter | a proof for every type; types or parameters without a counterpart (`P`, `L`, `S` on `Drain`, `NodeView`); (M); it also trusts the `std` impls | exists; an instantiated check |
| one owning-pointer newtype in the product (as `core::ptr::Unique`): the collections hold `Unique<T>` and the auto traits follow | (E) by construction, with one `unsafe impl` pair instead of 42 | (M) for that one type; the borrowing iterators still need a marker type | a product change in every owner; machine-code identity would have to be shown; outside "a proof does not change the product" |
| `trust-boundary` alone | nothing mechanical | (E) and (M) | none; the fixed list has no item for library ownership |

**Proposed rule text** (for confirmation, not in force):

> `auto-trait-shadow`. A row that is an `unsafe impl Send` or `Sync` has this
> basis when the checker establishes items 1 to 5 above for its type, its
> controls are detected, and the reading of each pointer is one of: owner of
> a closed owner or wrapper; `&'a mut` or `&'a` borrow pinned to its
> constructors; counted share whose counter protocol has its own basis. It is
> reported under its own name with the residual "the pointer is the only path
> to what its shadow field names, and no shared method writes through it"
> stated on every row. Whether that residual may be non-blocking is the
> owner's decision; if not, the rows stay stated until the `&self` write pin
> exists and the residual is narrowed to uniqueness.

**The 42 impls.** Bounds are of the impl; "shadow" is the reading of the raw
pointers. Covered means items 1 to 4 would compile with the stated shadow.

| File | Type | `Send` bounds | `Sync` bounds | Shadow of the pointers | Covered |
| --- | --- | --- | --- | --- | --- |
| `boxed.rs:229`, `232` | `Box<T: ?Sized, P>` | `T: Send, P: Send` | `T: Sync, P: Sync` | `ptr`: owner of one `T` | yes |
| `boxed/slice.rs:275`, `277` | `IntoIter<T, P>` | `T: Send, P: Send` | `T: Sync, P: Sync` | `ptr`: owner of the `[T]` allocation | yes |
| `btree_map.rs:41`, `43` | `BTreeMap<K, V, P>` | `K, V, P: Send` | `K, V, P: Sync` | `root`: owner of the node tree | yes |
| `btree_map/entry.rs:21`, `23` | `OccupiedEntry<'a, K, V, P>` | `K, V, P: Send` | `K, V, P: Sync` | `at`: position inside the `&'a mut` map | yes |
| `btree_map/entry.rs:25`, `27` | `VacantEntry<'a, K, V, P>` | `K, V, P: Send` | `K, V, P: Sync` | `at`: position inside the `&'a mut` map; `key` owned | yes |
| `btree_map/iter.rs:612`, `614` | `Iter<'a, K, V>` | `K: Sync, V: Sync` | `K: Sync, V: Sync` | `&'a` tree | yes |
| `btree_map/iter.rs:681`, `683` | `IterMut<'a, K, V>` | `K: Send, V: Send` | `K: Sync, V: Sync` | `&'a mut` tree (not the marker) | yes, with the declared shadow |
| `btree_map/iter.rs:1005`, `1007` | `IntoIter<K, V, P>` | `K, V, P: Send` | `K, V, P: Sync` | cursors: owner of the remaining nodes | yes, one owner |
| `btree_map/operations.rs:364`, `369` | `ExtractIf<'a, K, V, P, F, E>` | `K, V, P, F: Send` | `K, V, P, F: Sync` | cursors inside the `&'a mut` map; `F` owned; `E` only in `PhantomData<fn() -> E>` | yes; `F: Sync` conservative |
| `btree_map/view.rs:22`, `24` | `NodeView<'a, K, V>` | `K: Sync, V: Sync` | `K: Sync, V: Sync` | `&'a` subtree | yes |
| `hash_map.rs:51`, `52` | `HashMap<K, V, S, P>` | `K, V, S, P: Send` | `K, V, S, P: Sync` | `table.ctrl`: owner of the slots and control bytes | yes |
| `hash_map/iter.rs:191`, `192` | `Iter<'a, K, V>` | `K: Sync, V: Sync` | `K: Sync, V: Sync` | `&'a` table | yes |
| `hash_map/iter.rs:193`, `194` | `IterMut<'a, K, V>` | `K: Send, V: Send` | `K: Sync, V: Sync` | `&'a mut` table (not the marker) | yes, with the declared shadow |
| `hash_map/iter.rs:259`, `260` | `IntoIter<K, V, P>` | `K, V, P: Send` | `K, V, P: Sync` | `table`: owner; `scan.ctrl` an index into it | yes, one owner |
| `hash_map/iter.rs:432`, `433` | `Drain<'a, K, V, S, P>` | `K, V, P: Send`; `S` free | `K, V, P: Sync`; `S` free | detached `table`: owner; `map`: `&'a mut`, reached only as `.table` | only with the access pin |
| `hash_map/iter.rs:478`, `482` | `ExtractIf<'a, K, V, S, P, F>` | `K, V, P, F: Send`; `S` free | `K, V, P, F: Sync`; `S` free | `scan` inside the `&'a mut` map, reached only as `.table`; `F` owned | only with the access pin |
| `deque.rs:36`, `40` | `VecDeque<T, P, L>` | `T, P, L: Send` | `T, P, L: Sync` | `ptr`: owner of the ring | yes |
| `shared.rs:572`, `578` | `Strong<T: ?Sized, AtomicCount, P>` | `T: Send + Sync, P: Send + Sync` | the same | `ptr`: counted share (`Arc`) of the control block | (E) yes; (M) is the counter protocol |
| `shared.rs:584`, `590` | `Weak<T: ?Sized, AtomicCount, P>` | `T: Send + Sync, P: Send + Sync` | the same | counted share (`std::sync::Weak`) | (E) yes; (M) is the counter protocol |
| `string/edit.rs:209`, `210` | `Drain<'a, P, L>` | `P: Send, L: Send` | `P: Sync, L: Sync` | `owner`: `&'a mut String<P, L>` | yes |
| `vec.rs:93`, `94` | `Vec<T, P, L>` | `T, P, L: Send` | `T, P, L: Sync` | `ptr`: owner of the buffer | yes |

Every bound on `P` and `L` is with its policy trait (`AllocationPolicy`,
`SharedPolicy`, `LengthPolicy`). The hash `IntoIter` impls (`iter.rs:259`,
`260`) have no `SAFETY` comment. The table was read from the source.

**Probe** (scratch files, not in the tree; local copies
`target/verification/i16/unit5/pos.rs`, `neg1.rs`, `neg2.rs`; `rustc` 1.95.0,
`--crate-type lib`). For the six hash types only, with a stand-in policy
trait: the twelve generic assertions under exactly the impl bounds compile
with these shadows: a table that owns `Box<[(K, V)]>`; `&'a Table` for
`Iter`; `&'a mut Table` for `IterMut` (marker replaced); an owned table and
an index for `IntoIter`; for `Drain` and `ExtractIf` a `&'a mut Table` in
place of `map`, with `S` and `P` only in a marker. Each assertion needs the
outlives bounds `K: 'a` and so on, which the product types imply. Two
negative cases fail to compile as expected: `IterMut` with its marker kept
under `K: Send` (`K` cannot be shared between threads), and the literal
shadow `&'a mut Map<K, V, S, P>` with `S` unbounded (`S` cannot be sent).
The shadows of the other 30 impls were not compiled.

### Final checks and counts (2026-12-08)

On the final tree (the three steps above and the merge of `ba35fc2`), one at
a time (Rust 1.95.0, Kani 0.68.0 with CBMC 6.11, Verus 0.2026.11.02, z3
4.16.0):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/verify_hash_map.py` | pass; 476 verified, 0 errors | 25 s |
| `python3 scripts/verify_hash_map.py --kani --mutations` | pass, `complete=True`; 476 verified, 0 errors; 7 of 7 Kani harnesses; 58 controls detected (30 weakened callers and 1 lemma rejected by Verus, 4 changed product kernels rejected by Verus, 20 text comparisons, 2 Kani counterexamples, 1 compiler control), with the nine controls of this unit among them; 114 bindings | 16 min 46 s |
| `python3 scripts/test_verify.py` | 99 tests OK | 3 min 56 s |
| `bash scripts/verify.sh` (quick) | PASS (runner, format, tests, clippy all features and core) | 4 min 40 s |
| `bash scripts/verify.sh --check docs` | PASS (run before this subsection was added; the subsection changes no rustdoc) | 3 s |
| `premise_status.check_trusted` on the 114 bindings of the fresh summary | accepted | |

Not run: `scripts/source_certificate.py` (the full campaign; it reruns every
area and the four link profiles), `scripts/verify_hash_set.py`, Miri and the
link profiles. No machine-code comparison: `git diff 336ef86 -- src` is empty.

| Disposition (hash rows) | At `336ef86` | Final |
| --- | ---: | ---: |
| `solver-and-source-connected` | 0 | 1 |
| `trust-boundary` | 0 | 9 |
| `premise-stated-not-proved` | 114 | 104 |
| total | 114 | 114 |

Of the 104, 101 are rows of this unit and 3 are the unit 10 scenario. Ten
rows of the unit left the stated disposition: the `RawTable::empty` literal,
the 7 entropy call blocks and the 2 NEON blocks. Questions 1, 2 and 6 are
undecided; question 5 has a direction and the draft rule above.

### `Allocation` as an owner (owner decision on question 2 of 2026-12-08)

The record is "`Allocation` as an owner, and contracts over two Vec owners
(owner decisions of 2026-12-08)" on `claude/busy-turing-9o50cg` (`88f0a5e`):
`Allocation<C, P>` may be an `instantiated-kani` owner, with rule A local
facts, under three widenings limited to this owner. This step applies it. No
product file changed: under `src/` only `cfg(kani)` proof files differ from
`336ef86` (`src/shared/allocation_proofs.rs` is new; `src/shared/proofs.rs`
includes it).

**The owner.** `Allocation<C, P>` (`src/shared.rs`) has the fields `ptr`,
`layout`, `offset`. The scanner inventory has one literal of it (in `new`),
no assignment of a guard field (the only two assignments of the shared files
are the handle stores of `try_make_mut`), four `mem::forget` of a guard
(`finish`, the two cyclic constructors, `try_make_mut`) and 15 calls of
`Allocation::new`. Its invariant, for the value layout it was made for:
`allocation_layout::<C, P>(value) == Ok((layout, offset))`, the header ends at
or before `offset`, `offset <= layout.size()`, the payload fits behind it,
`offset` is a multiple of the payload alignment, and the allocation's
alignment is at least the header's and the payload's. The pairing of rule B
(the pointer is the allocation of `layout`) is shown by the drop of the guard
in the harness: Kani's deallocation check accepts exactly `(ptr, layout)`.

**The three widenings, as applied.**

| Widening | How it is applied | Pin | Kani product-defect control |
| --- | --- | --- | --- |
| 1. Whole-method harnesses at sized payloads with pointer access | the harnesses run `Allocation::new`, `data`, `drop` and the constructors on Kani's allocator, at the instantiations listed with each row; no storage stub | every item of the proof file by sha256; no `kani::assume`, `kani::any_where` or `kani::stub` in it | `allocation-drop-other-layout` (the guard deallocates the header layout: Kani's `rust_dealloc` layout check fails); `allocation-data-one-beyond` (`data` one byte further) |
| 2. Rows outside a function of the owner | a row is in a method of the guard, in a function whose pinned body calls `Allocation::new`, or in `control`, `clone_into` or `control_from_value`; and every function that calls one of those three holds a fresh guard (`check_rows`) | the call counts of the inventory (59 keys) and `ROWS`; a row entry must be exactly one bound row | `allocation-slice-control-shorter` (`[T]::control` with one element more); `allocation-box-copy-shifted` (the copy of `try_from_box_with` one byte into the payload) |
| 3. Local facts discharged at `core` callees | each row names the callee text in its block (`ptr::write`, `copy_nonoverlapping`, `NonNull::new_unchecked`, a pointer `add`, `InitSlot::new`, `prefix::initialize`); the Kani run of the real function checks that call for every input of the instantiation; no precondition stub | the callee text per row; the exact split of each contract's maintained `requires` into owner conjuncts and local facts (`SPLIT`) | `allocation-payload-write-shifted`; `allocation-slice-copy-one-more`; `allocation-str-copy-one-more` |

A further control breaks the closure itself: `allocation-layout-without-the-payload`
(`allocation_layout` extends the header by an empty layout), detected by the
invariant assertion.

**Harnesses** (`shared::proofs::allocation::`; 10 of 10 verified, 14 of 14
covers satisfied; about 65 s of solver time):

| Harness | Instantiation | Asserts |
| --- | --- | --- |
| `allocation_new_establishes_the_invariant_for_every_layout` | every valid value `Layout`; `LocalCount`, `Unmetered`; zeroed or not | the invariant; a refusal is `Error::Layout`; the guard dropped |
| `allocation_new_establishes_the_invariant_under_a_metered_header` | every valid value `Layout`; `AtomicCount`, `Budget::Limited` over a ledger of every limit | the invariant; the ledger holds `layout.size()` and is back at 0 after the drop |
| `allocation_data_is_the_payload_place` | every size below 2^16, alignments 1 to 4096 | `data` is the base plus the offset; the first and last payload byte are written |
| `allocation_sized_constructors_place_the_payload` | `u8`, `u64`, a three-word struct, a 64-aligned type | `try_new_in` and `try_init_in` (through `try_new_with_in`) read back the value |
| `allocation_unwritten_and_cyclic_constructors_place_the_payload` | `u64`, `[u64]` of length 2 | zeroed payloads read 0; the two cyclic constructors read back the value |
| `allocation_cloning_constructors_place_the_payload` | `u8`, `u64` | `try_from_ref`, `try_clone_payload_with` and the clone branch of `try_make_mut` read back the value on a distinct block |
| `allocation_slice_constructors_place_every_element_u64`, `..._u8` | every length 0 to 2, every content | `try_copy_from_slice`, `try_from_slice`, `try_from_vec_in`, `try_from_std_vec` read back every element |
| `allocation_text_constructors_place_every_byte` | `str` `""` and `"ab"`, `CStr` `"ab"` | the bytes read back |
| `allocation_box_conversion_places_the_payload` | `Box<u64>`, `Box<[u64]>` of length 2 | the payload read back after `try_from_box_with` |

Kani limits met, recorded so that they are not rediscovered: `Allocation::data`
on a guard of an arbitrary `Layout` fails Kani's offset check (CBMC bounds a
pointer offset), so `data` has its own harness with sizes from a `u16`; a C
string literal is not supported (the harness builds the `CStr` from bytes);
`==` on arrays and slices is `memcmp` and needs an unwinding bound per byte, so
the harnesses compare elementwise.

**Rows.** 31 rows; every old disposition is premise-stated-not-proved. One row
(`Allocation::data`) is `instantiated-kani`: the maintained `requires` of
`shared_data_caller` is exactly the three owner conjuncts. The other 30 are
`instantiated-kani+local`.

| Contract | Site | Function | New disposition | Instantiation |
| --- | --- | --- | --- | --- |
| `shared_value_caller` | `src/shared.rs:63` | `Allocation<C,P>::new` | `instantiated-kani+local` | every valid value Layout; LocalCount with Unmetered, AtomicCount with Budget::Limited |
| `shared_data_caller` | `src/shared.rs:84` | `Allocation<C,P>::data` | `instantiated-kani` | every valid value Layout; LocalCount with Unmetered, AtomicCount with Budget::Limited; Allocation::data at every size below 2^16 and alignment up to 4096 |
| `shared_value_caller` | `src/shared.rs:98` | `Allocation<C,P>::drop` | `instantiated-kani+local` | every valid value Layout; LocalCount with Unmetered, AtomicCount with Budget::Limited |
| `shared_value_caller` | `src/shared.rs:210` | `Strong<T,C,P>::try_new_in` | `instantiated-kani+local` | T = u8, u64, a three-word struct and a 64-aligned type; Rc, Unmetered |
| `shared_value_caller` | `src/shared.rs:223` | `Strong<T,C,P>::try_init_in` | `instantiated-kani+local` | T = u8, u64, a three-word struct and a 64-aligned type; Rc, Unmetered |
| `shared_pointer_frame` | `src/shared/convert.rs:20` | `control_from_value` | `instantiated-kani+local` | Box<u64> and Box<[u64]> of length 2; Rc, Unmetered |
| `shared_value_caller` | `src/shared/convert.rs:40` | `control_from_value` | `instantiated-kani+local` | Box<u64> and Box<[u64]> of length 2; Rc, Unmetered |
| `shared_payload_extent` | `src/shared/convert.rs:69` | `Strong<T,C,P>::try_from_box_with` | `instantiated-kani+local` | Box<u64> and Box<[u64]> of length 2; Rc, Unmetered |
| `shared_bytes_copy_caller` | `src/shared/convert.rs:76` | `Strong<T,C,P>::try_from_box_with` | `instantiated-kani+local` | Box<u64> and Box<[u64]> of length 2; Rc, Unmetered |
| `shared_header_caller` | `src/shared/convert.rs:131` | `Strong<[T],C,P>::try_from_std_vec_in` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_slice_copy_caller` | `src/shared/convert.rs:134` | `Strong<[T],C,P>::try_from_std_vec_in` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_header_caller` | `src/shared/convert.rs:207` | `Strong<T,C,P>::try_from_ref_in` | `instantiated-kani+local` | T = u8 and u64; Rc, Unmetered; str "" and "ab", CStr "ab"; Rc, Unmetered |
| `shared_header_caller` | `src/shared/convert.rs:208` | `Strong<T,C,P>::try_from_ref_in` | `instantiated-kani+local` | T = u8 and u64; Rc, Unmetered; str "" and "ab", CStr "ab"; Rc, Unmetered |
| `shared_value_caller` | `src/shared/value.rs:64` | `T::clone_into` | `instantiated-kani+local` | T = u8 and u64; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:72` | `[T]::clone_into` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_prefix_driver` | `src/shared/value.rs:75` | `[T]::clone_into` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_prefix_driver` | `src/shared/value.rs:78` | `[T]::clone_into` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_bytes_copy_caller` | `src/shared/value.rs:88` | `str::clone_into` | `instantiated-kani+local` | str "" and "ab", CStr "ab"; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:104` | `Strong<T,C,P>::try_clone_payload_with` | `instantiated-kani+local` | T = u8 and u64; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:105` | `Strong<T,C,P>::try_clone_payload_with` | `instantiated-kani+local` | T = u8 and u64; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:127` | `Strong<T,C,P>::try_make_mut` | `instantiated-kani+local` | T = u8 and u64; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:145` | `Strong<T,C,P>::try_make_mut` | `instantiated-kani+local` | T = u8 and u64; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:231` | `Strong<[T],C,P>::try_from_slice_in` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:232` | `Strong<[T],C,P>::try_from_slice_in` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:242` | `Strong<[T],C,P>::try_copy_from_slice_in` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_slice_copy_caller` | `src/shared/value.rs:244` | `Strong<[T],C,P>::try_copy_from_slice_in` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:271` | `Strong<[T],C,P>::try_from_vec_in` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_slice_copy_caller` | `src/shared/value.rs:274` | `Strong<[T],C,P>::try_from_vec_in` | `instantiated-kani+local` | [u8] and [u64] of every length 0 to 2 and every content; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:329` | `Strong<str,C,P>::try_from_str_in` | `instantiated-kani+local` | str "" and "ab", CStr "ab"; Rc, Unmetered |
| `shared_header_caller` | `src/shared/value.rs:330` | `Strong<str,C,P>::try_from_str_in` | `instantiated-kani+local` | str "" and "ab", CStr "ab"; Rc, Unmetered |
| `shared_bytes_copy_caller` | `src/shared/value.rs:414` | `core::ffi::CStr::clone_into` | `instantiated-kani+local` | str "" and "ab", CStr "ab"; Rc, Unmetered |

Four of the 31 were not in the 33 rows counted for groups A, F and V: the
fresh-guard header rows of `try_clone_payload_with` and `try_make_mut`
(`src/shared/value.rs:104`, `:105`, `:127`, `:145`). They are the same
pattern (a constructor function that holds a fresh guard and hands its pointer
to `control` and `clone_into`), and the design had called them group F; they
are applied here and named in the report. Of the 33, 27 are in the table; 5
were bound earlier as `NonNull` rows (`uninit_slice` and the four `control`
bodies); 1 stays stated: the byte copy of the `native_shape` macro (`OsStr`,
`Path`), which needs a harness under the `std` feature that was not added.

**Wiring.** `premise_status.allocation_basis` grants a row its basis only with
the marker `allocation-closure:checked` (the certificate adds it after
`allocation_closure.check` and `check_rows` pass), all 10 harnesses and all 8
Kani controls in the verified set. `scripts/verify_shared.py` runs the check
on every run, expects 45 harnesses under `shared::proofs::` (20 model, 15
credit, 10 allocation), and with `--kani --mutations` runs both sets of Kani
controls into its summary.

**Controls refused by the text and table checks** (12,
`allocation_closure.py --controls`): a guard field assigned; a second guard
literal; a guard forgotten in another constructor; a harness with a
`kani::assume`; a harness assertion removed; the guard pointer handed to
`control` by a function without a fresh guard; a row whose block no longer
holds its pinned callee; a row in a function that holds no guard; a `requires`
split with an unlisted conjunct; an `instantiated-kani` row of a contract with
local facts; an entry without a site; a harness that does not run its site's
function. The unit test `test_allocation_guard_rows_need_the_checked_closure`
also shows every row stated without the marker, any one harness or any one
control, and the rows that need more stated with everything present.

**Checks** (this tree, one at a time):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/allocation_closure.py --controls --kani --kani-controls` | 59 site keys, 31 rows, 8 contract splits; 10 of 10 harnesses, 14 of 14 covers; 12 controls refused; 8 Kani controls detected | 2 min 52 s |
| `python3 scripts/verify_shared.py --kani --mutations` | PASS, exit 0: 187 bindings; model 462 verified and 0 errors; Kani 45 of 45, 2 of 2 budget, 6 of 6 reduced-count; credit and allocation harnesses again by exact name with their covers; 8 and 8 Kani controls detected; 34 Verus and compiled controls detected | 13 min 2 s |
| `python3 scripts/test_verify.py` | 103 tests OK | 2 min 39 s |
| `bash scripts/verify.sh` (quick) | PASS: runner, format, tests, clippy all features and core | 2 min 58 s |
| `python3 scripts/check_unsafe_inventory.py` | OK, 608 blocks | 14 s |

The `allocation_closure.py` run was made before the wiring of
`premise_status.py`, `verify_shared.py` and the tests; the closure script
itself did not change afterwards, and the `verify_shared.py` run above reran
its harnesses and Kani controls. Not run on this tree: `owner_closure.py
--controls` and `verify_deque.py` (no file they read changed since the merged
tree's run), `scripts/source_certificate.py` (the lines that add the marker and
the controls to its verified set were not executed), Loom, Miri.

**Unit counts** (shared bindings under `src/shared.rs` and `src/shared/`;
verified set from the summary of the `verify_shared.py --kani --mutations`
run above):

| Disposition | `336ef86` | After the first step | Now |
| --- | ---: | ---: | ---: |
| solver-and-source-connected | 13 | 21 | 21 |
| `trust-boundary` | 0 | 10 | 10 |
| `pinned-credit-induction+trust` | 0 | 26 | 26 |
| `instantiated-kani` | 0 | 0 | 1 |
| `instantiated-kani+local` | 0 | 0 | 30 |
| premise-stated-not-proved | 121 | 77 | 46 |
| total | 134 | 134 | 134 |

81 rows are moved against `336ef86` in all (75 under `src/shared*`, 6 under
`src/budget*`). The certificate was not run.

**Rows left stated in the unit (46)**, by reason:

- the payload of a block reached through a handle that exists on entry
  (`shared_value_caller` in `try_unwrap`, `into_inner`, `get_mut`,
  `drop_slow`, `as_ref`, `try_make_mut`, the cyclic constructors;
  `shared_payload_extent`, `shared_prefix_driver` and the byte copy of
  `try_make_mut`): the handle's block was built by a guard, but no approved
  rule carries the guard's extent from the constructor to a later function;
- the 7 `shared_source_retirement` rows (`Layout::for_value(..).size() <=
  isize::MAX`);
- the 14 `AtomicCount` rows (question 3) and `LocalCount::retire`;
- the macro rows that expand at user sites, the `assume_init` handle rows and
  `try_into_array`, `try_default` (a typed transfer through `from_raw` with a
  caller or compiler promise beside the credit);
- the `native_shape` byte copy (needs the `std` feature harness).

### The `native_shape` byte copy under the `std` feature (2026-12-08)

The one row of groups A, F and V that the previous subsection left stated: the
`copy_nonoverlapping` of the `clone_into` that the macro `native_shape`
expands for `OsStr` and `Path` (`src/shared/value.rs:451`,
`shared_bytes_copy_caller`). It fits the three approved widenings as they
stand, so no decision was needed; the coordinator named it as work that could
go on.

- Harness `shared::proofs::allocation::allocation_native_shape_constructors_place_every_byte`,
  compiled only with the `std` feature: `Rc::<OsStr>::try_from_ref` and
  `Rc::<Path>::try_from_ref` of `""` and `"ab"`, the bytes read back.
  `allocation_closure.STD_HARNESSES` lists it; `allocation_closure.kani` runs
  it in a second Kani invocation with `--features std`. The default build has
  the other 10 allocation harnesses, so the shared Kani job still expects 45.
- Row entry `(src/shared/value.rs, native_shape)` in `allocation_closure.ROWS`,
  `instantiated-kani+local`, instantiation "OsStr and Path \"\" and \"ab\" (std
  feature); Rc, Unmetered". The macro is accepted by `check_rows` beside
  `control`, `clone_into` and `control_from_value`: its expansion is the
  `clone_into` and `control` of the two native shapes, and the callers of those
  hold a fresh guard (the same check).
- Kani product-defect control `allocation-native-copy-one-more` (widening 3:
  the copy length plus one), detected by the harness under `--features std`.
- The row basis needs this harness and this control in the verified set, like
  every other row of the closure.

Checks on this tree, one at a time:

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/allocation_closure.py --controls --kani --kani-controls` | 59 site keys, 32 rows; 11 of 11 harnesses (10 default, 1 `std`); 12 controls refused; 9 Kani controls detected | 3 min 15 s |
| `python3 scripts/verify_shared.py --kani --mutations` | PASS, exit 0: 187 bindings; Kani 45 of 45, 2 of 2 budget, 6 of 6 reduced-count; the allocation harnesses again by exact name (10 and 1); 8 credit and 9 allocation Kani controls detected; 34 Verus and compiled controls detected | 13 min 10 s |
| `python3 scripts/test_verify.py` | 103 tests OK | 2 min 50 s |
| `bash scripts/verify.sh` (quick) | PASS | 3 min 16 s |

Unit counts now (shared bindings under `src/shared.rs` and `src/shared/`):
`instantiated-kani+local` 31 (was 30), premise-stated-not-proved 45 (was 46);
the other dispositions are unchanged. 82 rows are moved against `336ef86`.

#### Merges of unit 5 and of unit 6, second step: coordinator verification (2026-12-08)

`claude/i16-hash` at `d1b789f` was merged in `d7be86a`, and
`claude/i16-shared` at `c7a0507` in `43ffd6a` (both labelled WIP). The
second merge also removed duplicated rows 5 and 6 that the coordinator's
earlier conflict resolution had left in the Units table. Run by the
coordinator, one after another.

On `d7be86a` (no file under `src/` changed):

| Check | Result |
| --- | --- |
| `python3 scripts/verify_hash_map.py --kani --mutations` | pass, complete |
| `python3 scripts/test_verify.py` | 102 tests OK |
| `python3 scripts/verify_shared.py` | pass |
| `python3 scripts/credit_closure.py --controls`, `charge_closure.py --controls`, `check_unsafe_inventory.py` | pass |

On `43ffd6a`:

| Check | Result |
| --- | --- |
| `python3 scripts/allocation_closure.py --controls --kani --kani-controls` | pass; 59 site keys, 31 rows, 8 splits, 10 harnesses, 12 text controls refused, 8 Kani product-defect controls detected |
| `python3 scripts/verify_shared.py --kani --mutations` | pass |
| `python3 scripts/credit_closure.py --controls --kani --kani-controls` | pass |
| `python3 scripts/test_verify.py` | 103 tests OK |
| `python3 scripts/charge_closure.py --controls`, `check_unsafe_inventory.py` | pass |
| machine code of the five product binaries against `72c1872` | same 691/834/706/645/573, different 0 |
| certificate recount (local; fresh `hash-map` and `shared` summaries, the others reused) | below |

Not run: `scripts/source_certificate.py`, `verify_hash_set.py`, `cargo test`,
clippy, Miri, Loom. The NEON rows are aarch64-only; nothing on this host
executes them.

| Disposition | Before (`b9d87f6`) | After unit 5 | After unit 6 step 2 |
| --- | ---: | ---: | ---: |
| `solver-and-source-connected` | 139 | 140 | 140 |
| `instantiated-kani` | 38 | 38 | 39 |
| `instantiated-kani+local` | 79 | 79 | 109 |
| `trust-boundary` | 15 | 24 | 24 |
| `premise-stated-not-proved` | 757 | 747 | 716 |
| total | 1,197 | 1,197 | 1,197 |

Applied by precedent and reported to the owner: four rows outside the 33 of
the approved list, the fresh-guard rows of `try_clone_payload_with`
(`src/shared/value.rs` 104, 105) and of `try_make_mut` (127, 145). The
coordinator read both bodies: each holds a guard from `Allocation::new` and
hands its pointer to `control` and `clone_into`.

The 13 rebound auto-trait rows of unit 5 stay stated. The draft rule
"auto-trait shadow" and the composition rule for the 13 payload rows of
unit 6 are not applied to any row.

#### Merges of unit 4, second report, and of the unit 6 `native_shape` row: coordinator verification (2026-12-08)

`claude/i16-shared` at `c09096d` and `claude/i16-deque-local` at `c3732ea`
were merged (the second in `8015d29`, labelled WIP). Run by the coordinator
on `8015d29`, one after another:

| Check | Result |
| --- | --- |
| `python3 scripts/verify_deque.py --kani --mutations` | pass |
| `python3 scripts/owner_closure.py --controls` | pass |
| `python3 scripts/verify_shared.py --kani --mutations` | pass |
| `python3 scripts/credit_closure.py --controls --kani --kani-controls` | pass |
| `python3 scripts/allocation_closure.py --controls --kani --kani-controls` | pass; 32 rows, 11 harnesses (10 default, 1 under `std`), 9 Kani controls detected |
| `python3 scripts/test_verify.py` | 105 tests OK |
| `python3 scripts/charge_closure.py --controls`, `check_unsafe_inventory.py` | pass |
| machine code of the five product binaries against `72c1872` | same 691/834/706/645/573, different 0 |
| certificate recount (local; fresh `vec-deque` and `shared` summaries, the others reused) | below |

Not run: `scripts/source_certificate.py`, `verify_source.py` groups,
`cargo test`, clippy, Miri, Loom.

| Disposition | Before (`ee9d1ba`) | After |
| --- | ---: | ---: |
| `instantiated-kani+local` | 109 | 118 |
| `instantiated-kani+trust` | 15 | 20 |
| `instantiated-kani+guard` (draft, not confirmed by the owner) | 0 | 10 |
| `trust-boundary` | 24 | 25 |
| `premise-stated-not-proved` | 716 | 691 |
| total | 1,197 | 1,197 |

The 10 rows of the draft basis `instantiated-kani+guard` are reported to the
owner as pending: counted with them the stated rows are 701. Applied by
precedent and reported to the owner: `value: &T` of `resize` as a rule C
conjunct (3 rows), and the existing item `std-adoption` for
`VecDeque::try_from_std_in` (1 row).

#### Unit 4, question 3: owner decision on the Drain guard basis (2026-12-08)

The coordinator put three options to the owner for the 10 rows of the draft
basis `instantiated-kani+guard`: (a) accept the draft under a name that says
it is a projection, (b) prove the real product guard with Kani through a
`cfg(kani)`-only module inside the product file, (c) leave the rows stated.
The owner's answer, in the owner's words: "나 한번 시도해봐" (try option b).

What this permits and what it does not:

- A `cfg(kani)`-only module may be added inside `src/deque/iter.rs` so that a
  Kani harness can build an arbitrary `Drain` guard state and run the real
  guard methods (`next`, `next_back`, `fmt`, `Drop`/`Finish`) and the helpers
  behind them. This is an attempt, one step wider than the approved
  `cfg(kani)`-only loop invariant annotations: a module instead of an
  annotation, limited to this file and this guard.
- The product build must not change: after the edit the machine code of the
  five product binaries is compared with `72c1872` and must be identical.
- No runtime check, clamp, branch, reordering or field may be added; no
  visibility of a product item may change outside `cfg(kani)`.
- Until the Kani proof of the product guard passes with product-defect
  controls, the 10 rows are not counted as closed. The draft basis
  `instantiated-kani+guard` is not confirmed; the unit returns the 10 rows to
  `premise-stated-not-proved` or keeps them reported separately as pending,
  and no other row takes the draft basis.
- If the attempt fails (Kani limits, memory, a needed product change), the
  unit stops and reports the state and the reason; options (a) and (c) go
  back to the owner.

## Unit 4, question 3: Kani proof of the product Drain guard (2026-12-08)

Authority: "Unit 4, question 3: owner decision on the Drain guard basis"
(commit `711ab1c`): try option (b), a Kani proof of the product guard through
a `cfg(kani)`-only module inside `src/deque/iter.rs`, with the product machine
code unchanged, and the rows not counted until the proof and its
product-defect controls pass.

**Result.** The proof passes for `Drain::next`, `Drain::next_back` and
`Drop for Drain`/`Finish`, and not for `Debug for Drain`. Of the 10 rows of
the draft basis, 7 keep `instantiated-kani+guard` (now resting on the Kani
proof; the basis is still a draft for the owner to confirm) and 3 are back to
`premise-stated-not-proved`:

| Rows | Before this step | Now |
| --- | ---: | ---: |
| `instantiated-kani+guard`: `Drain::next` 1, `next_back` 1, `Finish::drop` 2, `copy_ring` 3 | 10 | 7 |
| `premise-stated-not-proved`: `Debug for Drain` 1, the `unsafe fn slot` 2 | 30 | 33 |

The deque rows are now 6 `no-premise`, 48 rule A, 5 rule C, 7 guard, 1
`trust-boundary` and 33 stated (same local recount).

**Why `fmt` is not proved.** `Debug for Drain` walks a copy of the span
through `core::fmt::DebugList::entries` in a loop with no bound; a harness from
an arbitrary guard state cannot bound it without an assumption, and no
assumption beyond the fixture is admitted. Its Verus guard caller
(`deque_drain_fmt_guard`) is verified but the row is not counted. `slot` is
discharged only by its callers and `Drain::fmt` is one of them, so its 2 rows
are stated too. This is a departure from the 10 rows of the draft and is
reported to the owner (a bounded harness, or acceptance of the Verus caller
for this one read-only method, would be the owner's decision).

**Product edit (the whole of it)**, at the end of `src/deque/iter.rs`:

```
// Kani harnesses of the Drain guard invariant (issue #16, unit 4).
#[cfg(kani)]
#[path = "guard_proofs.rs"]
mod guard_proofs;
```

No other non-proof file changed. In `cfg(kani)` proof files:
`src/deque/proofs.rs` (`mod closure` is `pub(in crate::deque)`),
`src/deque/closure_proofs.rs` (`closure_deque` and `closure_exit` are
`pub(in crate::deque)`), and the new `src/deque/guard_proofs.rs`.

**Machine code.** The five benchmark executables (`deque`,
`jzap-throughput-analysis`, `string`, `binary_heap`, `scratch_slice` of
`tools/throughput-analysis`), `cargo build --release --locked` with
`RUSTFLAGS="-C symbol-mangling-version=v0"`, in `/home/user/cgA/w`
(`git archive 72c1872`), `/home/user/cgB/w` (the tree before the edit,
`711ab1c`) and `/home/user/cgC/w` (this tree):
`tools/perf-audit/codegen_diff.py` reports 691, 834, 706, 645 and 573 function
bodies, 0 different and none present in one build only, for A against C and
for B against C. The files are not byte-identical across the three
directories (not rebuilt in one directory this time; the comparison is by
function body).

**Harnesses** (`deque::iter::guard_proofs::`, group `deque-closure`, an extra
invocation; `T = ()`, `Unmetered`, `LengthLimit` of every word and
`Unlimited`). The fixture `closure_guard` builds a `Drain` literal over a
`closure_deque` owner with arbitrary span, `start`, `end` and `tail` and
assumes only `closure_guard_invariant`: the owner's length is `start`,
`start <= span.front <= span.back <= end`, and `end + tail <= capacity`
without overflow (registered in `owner_closure.HELPERS`, owner VecDeque).

| Harness | Runs | Asserts | Solver time (alone) |
| --- | --- | --- | ---: |
| `guard_constructor_establishes_the_invariant` | `drain` with any pair of bounds on an arbitrary closed owner | the guard invariant; `end + tail` is the old length | 3.0 s |
| `guard_steps_preserve_the_invariant` | `next` or `next_back` from an arbitrary guard | `Some` exactly when the span is not empty; the index read is inside the drained range and below `end + tail`; the other span end, `end` and `tail` unchanged; the guard invariant | 2.4 s |
| `guard_drop_restores_the_owner_invariant` | `drop` from an arbitrary guard (`kani::unwind(2)`, unwinding assertions succeed) | the owner's length is `start + tail`; the owner invariant and limit | 1.9 s |

All covers are satisfied (a nonempty drained range with a prefix and a tail;
a step that leaves a nonempty span). `local_acceptance.check_guard_kani`
requires, for a guard caller: its harnesses in a certificate group, admissible
and on a closed owner; the pinned pair invariant and the pinned assertions;
and each harness's product-defect control registered. The Verus guard callers
and the writer-set pins of the draft remain conditions as well.

**Controls.** Four product defects, each a solver counterexample of the named
harness (`verify_source.CONTROLS`): `guard-deque-drain-tail` (`drain` computes
the tail from `start`), `guard-deque-next-from-back`,
`guard-deque-next-back-from-front` (a step takes the other end of the span),
`guard-deque-finish-length` (`Finish::drop` publishes `end + tail`).
`FOUNDATION_CONTROLS` is 193. Script controls in
`test_deque_growth_and_guard_refuse_each_unsound_case`: a harness out of its
group, with an assumption or a weaker assertion, a weaker pair invariant, a
missing control; `deque_drain_fmt_guard` and `deque_slot_caller` stay stated.

**Run**, one at a time on the final tree:

| Check | Result |
| --- | --- |
| the three guard harnesses alone (`cargo kani --lib --exact`, `--object-bits 10`) | 3 of 3 verified |
| `python3 scripts/verify_source.py --group deque-closure --mutations` | pass, 1,183 s; 29 of 29 controls detected (4 new) |
| `python3 scripts/verify_deque.py --kani --mutations` | pass, 969 s, `complete=True`; 471 maintained functions verified, 0 errors; 9 Kani model harnesses; 61 solver, 18 text and 11 compiled controls detected |
| `python3 scripts/owner_closure.py --controls` | pass; six owners closed, 26 of 26 controls detected |
| `python3 scripts/test_verify.py` | 105 tests OK |
| `cargo test --locked --features std` | 463 passed, 0 failed |
| `python3 scripts/charge_closure.py --controls` | pass; 20 scanner, 5 group closure and 7 trust row controls refused |
| `python3 scripts/verify.py --area deque --check clippy`, `cargo fmt --all --check` | PASS, clean |

Not run: `scripts/source_certificate.py`, the other `verify_source.py` groups,
`scripts/verify_owner_protocol.py`, Miri.

#### Merge of the Kani proof of the product Drain guard: coordinator verification (2026-12-08)

`claude/i16-deque-local` at `9da7407` was merged in `d5422e8` (labelled WIP).
The product edit is four lines at the end of `src/deque/iter.rs` (a comment
and `#[cfg(kani)] #[path = "guard_proofs.rs"] mod guard_proofs;`). Run by the
coordinator on `d5422e8`, one after another:

| Check | Result |
| --- | --- |
| machine code of the five product binaries against `72c1872` | same 691/834/706/645/573, different 0 |
| `python3 scripts/verify_source.py --group deque-closure --mutations` | pass; the four `guard-deque-*` controls detected |
| `python3 scripts/verify_deque.py --kani --mutations` | pass |
| `python3 scripts/owner_closure.py --controls` | pass |
| `python3 scripts/test_verify.py` | 105 tests OK |
| `python3 scripts/charge_closure.py --controls`, `check_unsafe_inventory.py` | pass |

Not run: `scripts/source_certificate.py`, the other `verify_source.py` groups,
`cargo test`, clippy, Miri.

Recount: `instantiated-kani+guard` 10 to 7, `premise-stated-not-proved` 691
to 694 (`Debug for Drain` 1 row and `unsafe fn slot` 2 rows returned to
stated: no Kani proof of `fmt` was obtained). The basis name and text for the
7 rows are still not confirmed by the owner: counted with them the stated
rows are 701.

#### Unit 4, question 3: the basis `instantiated-kani+guard` confirmed by the owner (2026-12-08)

The coordinator asked whether the 7 rows that rest on the Kani proof of the
product `Drain` guard (merge `d5422e8`, verified in `a55160f`) take the basis
under the name `instantiated-kani+guard`, reported with its instantiation
(`T = ()`, `LengthLimit` of any word and `Unlimited`), as the same structure
as `instantiated-kani` on a closed owner with a guard in the owner's place.
The owner's answer, in the owner's words: "1번은 그렇게 하고" (do that for
question 1).

Confirmed scope: the 7 rows (`Drain::next` 1, `Drain::next_back` 1,
`Drop for Drain`/`Finish` 2, `copy_ring` 3). The basis requires the Kani
harnesses of the real product guard (constructor establishes the guard
invariant, each step preserves it, drop restores the owner invariant), their
product-defect controls, the closed owner and the pinned writer set. The
three returned rows (`Debug for Drain` 1, `unsafe fn slot` 2) stay
`premise-stated-not-proved`. A guard of another type or file needs its own
Kani proof and is not covered by this record.

Counts after this record: `instantiated-kani+guard` 7, confirmed;
`premise-stated-not-proved` 694.

#### Owner decisions of 2026-12-08: `Send`/`Sync` direction and the B-tree internal-children forms

**1. `unsafe impl Send/Sync` rows (unit 5 question 5, all 42 impl lines).**
The coordinator explained that the premise of such an impl is the library's
own obligation, not a caller's: the raw pointer is a private field, so safe
user code cannot break it. Only a pointer handed over through a public
`unsafe fn` (for example `Vec::from_raw_parts`) is a caller promise, and those
rows are already `trust-boundary`. Proposed direction: a type's impl rows
close only when all three of the following hold, each mechanical:

- (E) equivalence: a shadow type, with each raw pointer replaced by what it
  stands for, gets the auto trait from the compiler under exactly the impl's
  bounds (a generic assertion, so it holds for every type argument), with
  compile-fail cases per bound;
- (O) ownership: the type's owner closure or ownership induction already in
  this document is the evidence that the pointer is used only as that owner
  or borrow; the row cites it;
- (W) no `&self` write: a new scanner proves that no method taking `&self`
  writes through the pointer (the same kind of pinned writer-set scanner as
  the existing ones), with defect controls.

Types whose `&self` methods write through the pointer on purpose (the atomic
counters of `Arc`) do not fit (W) and stay stated, as the owner already
decided for the Arc counter rows. The owner's answer, in the owner's words:
"ㅇㅇ 그방향으로 하고" (yes, that direction). The rule text and the scanner are
still to be written; no row moves before they exist, pass and are recorded.

**2. B-tree internal-children merge and steals (unit 3 item 6).**
Measured: these forms verify in Kani only with the parent index and both
occupancies fixed (14 to 19 minutes per case); the exhaustive split is 3,388
cases, about 900 machine-hours. The owner chose option (b): the
internal-children forms close by the Verus model with its source text pins
(the projection-kind trust boundary of the direction recorded in `1145040`),
and Kani runs a few boundary cases of the real product code, reported as
**samples**, not as a proof. The certificate must name these rows with a
basis that says so (name to be fixed with the rule text) and must not count
the samples as an exhaustive Kani proof.

The exhaustive campaign itself: the owner's view, in the owner's words, "별도
클라우드 유료로 한번 해서 돌려버리고 아주가끔씩 돌리는게 맞아보이는데" (run it once
on separate paid cloud machines, and then only very occasionally). So the
unit prepares a case generator and a runner (each case a separate run, a
resumable result file, the exact commands and tool versions), runnable on any
number of machines. Starting a paid run needs the owner's explicit go ahead
at that time; it is not started by this record.

#### Unit 6: owner decision on the composition of the credit and allocation closures (2026-12-08)

The 13 rows of group (a) (the payload of a block reached through an existing
handle: `shared_value_caller` in `try_unwrap`, `into_inner`, `get_mut`,
`drop_slow`, `as_ref`, `try_make_mut` and the cyclic constructors;
`shared_payload_extent` and `shared_prefix_driver` in `try_init_slice_in`;
the byte copy of `try_make_mut`) need "the block this handle points to holds
the payload at the place and layout its guard built". Two approved bases each
give half: the credit closure (`pinned-credit-induction+trust`: a live handle
keeps the block allocated) and the allocation closure (`Allocation` as an
owner: at construction the block's payload place and layout are right).

The coordinator proposed joining them, and the owner approved it, in the
owner's words: "가로 진행해" (go with option a). Conditions, all required:

1. **Writer set of the handle pointer.** A scanner pins every write of the
   pointer field of `Strong`/`Weak` (and of any handle type the rows use);
   each written value is either the result of `Allocation::finish` on a
   guard of the allocation closure, or a copy of the pointer of another live
   handle of the same block. Any other source fails the check. This is the
   same kind of pinned writer-set induction as `pinned-ownership-induction`.
2. **Liveness.** The credit closure is checked on the same source (its
   marker and Kani controls in the verified set), so the block is not freed
   while a handle is live.
3. **Initialization.** For the cyclic constructors, where `Weak` handles
   exist before the payload is written, a row closes only if the credit
   closure shows that a strong count above zero implies the payload is
   initialized; otherwise the row stays stated.
4. **Controls.** Product-defect controls (a handle pointer from another
   source; a pointer offset; a cyclic read before initialization) must be
   refused or detected.
5. **Report.** The rows are reported under their own basis name (proposed
   `pinned-handle-induction`, with `+trust` if any row inherits a trust item
   from the credit closure), counted separately, never as a solver proof.

No product change; any `cfg(kani)` addition needs the machine-code identity
check.

#### Unit 6, composition: owner decision on question A, inline `finish` (2026-12-08)

Condition 1 of the composition record (`699434f`) admits a handle pointer only
from `Allocation::finish` or from a copy of another live handle. The unit
found three sites that write `finish` out inline instead of calling it:
`try_new_cyclic_in` and `try_init_cyclic_in` (`src/shared.rs`: the guard's
pointer cast, `core::mem::forget(a)`, then the `Weak` and `Strong` literals)
and the move branch of `try_make_mut` (`src/shared/value.rs`: `this.ptr = ptr`
from `control::<C, P>(a.ptr)`, then `forget(a)`). `finish`'s whole body is
`core::mem::forget(self); Strong { ptr, .. }`.

The owner's answer, in the owner's words: "ㅇㅇ 인정해 진행해" (yes, accepted,
go ahead). Condition 1 now also admits, as equal to `finish`, exactly these
three sites, each only while all of the following are pinned on the source:
the pointer is derived from that function's own guard `a`; `forget(a)` of that
guard is in the same function; the guard is not used after the `forget`; the
order of the statements. Product-defect controls: the `forget` removed, the
pointer taken from another guard or another source, a use of the guard after
the `forget`; each must be refused. A new inline site is not covered and
fails the check. Condition 3 (initialization for the two cyclic constructors)
is unchanged. Question B (`from_raw` sources) is still open.

#### Merge of the Vec and Box local premises: coordinator verification (2026-12-08)

`claude/i16-vec-box-local` at `674a408` was merged in `0e0d415` (labelled
WIP). The coordinator reconciled two semantic clashes with the VecDeque unit
in that commit (no conflict marker): the Vec discharge constants of
`local_acceptance.py` renamed `_VEC_RESIZE` and `_VEC_PUSH`; the new
exact-local check of `split()` skips the VecDeque kernel rows, which are
discharged by their callers through the pinned call tables;
`FOUNDATION_CONTROLS` 199 and the `check_instantiated` count 79 recounted on
the merged tree. No file under `src/` outside the proof modules changed.

Run by the coordinator on `0e0d415`, one after another:

| Check | Result |
| --- | --- |
| `python3 scripts/test_verify.py` | 113 tests OK |
| `python3 scripts/owner_closure.py --controls` | pass |
| `python3 scripts/charge_closure.py --controls`, `check_unsafe_inventory.py` | pass |
| `python3 scripts/verify_owner_protocol.py --mutations` | pass |
| `python3 scripts/verify_deque.py --kani --mutations` | pass |
| `python3 scripts/verify_source.py --group vec-cursors --group vec-layout-growth --group owner-metadata --mutations` | pass; 66 controls detected |
| `python3 scripts/verify_source.py --group deque-closure --mutations` | pass; 29 controls detected |

A first run of the `verify_source.py` step with all four groups together was
stopped by the coordinator's two-hour job limit before it finished; it is not
counted. The two runs above replace it.

Not run: `scripts/source_certificate.py`, the other `verify_source.py`
groups, `cargo test`, clippy, Miri.

Recount: `instantiated-kani` 39 to 117, `instantiated-kani+local` 118 to 129,
`trust-boundary` 25 to 31, `premise-stated-not-proved` 694 to 599 (95 rows).
Reported to the owner as applied by the unit beyond the record's wording: the
two `Vec<u8>` suffix-guard rows of `try_write_fmt`, which decision 3 keeps
stated, are rebound to the stated contract `extend_operation`; they stay
stated.

#### Unit 6, composition: owner decision on question B, `from_raw` sources (2026-12-08)

Every handle rebuilt by `Strong::from_raw` / `Weak::from_raw` is also a
handle of the induction. Sources: (1) a user call of the public `unsafe fn
from_raw`; (2) the library callers that take a pointer from `into_raw` of a
live handle of the same block and rebuild it with a type change
(`into_slice`, `into_bytes`, `try_into_array`, the two `assume_init`,
`downcast`, `decrement_strong_count`); (3) the library's macros expanded at a
user site (`rc_unsize`, `rc_weak_unsize`, `pin_rc_unsize`).

The coordinator proposed: (1) is the caller's promise stated in the `# Safety`
section, so those rows take the `+trust` form with the existing item
`public-unsafe-caller`; (2) and (3) are library code, so no trust: each cast
is pinned on the source, and a Kani harness rebuilds the handle through the
real cast and reads the payload through the new handle, checking its place
and extent, at stated instantiations, with a product-defect control per cast
(a wrong length, a wrong offset). The owner's answer, in the owner's words:
"ㅇㅇ 인정해 진행해" (yes, accepted, go ahead).

Scope: only the listed library callers and macros; a new caller or macro
fails the check until it has its own pin and harness. The rows report the
instantiations of those harnesses. Conditions 1 to 5 of `699434f` and the
decision on question A (`07fe4e4`) are unchanged.

#### Auto-trait rows: owner decision on the form of (W) (2026-12-08)

The hash unit stopped at condition (W) of the auto-trait direction
(`6860804` item 1): a source-text scanner cannot resolve the receiver of
many method calls (closure parameters, iterator adapters, calls through a
generic bound), so its findings depend on approximations the rule would have
to trust. Options put to the owner: (a) a (W) checker over the compiler's MIR
text of the pinned nightly toolchain Kani already uses, with callees resolved
and every local typed; (b) the source-text scanner with a pinned reviewed list
of unresolved sites; (c) leave (W) stated. The owner's answer, in the owner's
words: "가" (option a).

Scope and conditions:

- (W) is checked on MIR text produced by the pinned toolchain from the
  unchanged product source; the toolchain version and flags are recorded with
  each run. No product file changes.
- Taint starts at every method that takes `&self` of the impl's type and
  follows only pointer- and reference-typed values; a write through a value
  derived from the type's raw pointer field fails the check. Calls are
  followed by their resolved callee; an unresolvable call (a dynamic or
  external callee that can receive such a value) fails the check rather than
  being assumed safe.
- Product-defect controls: a deliberate `&self` write through the pointer in
  a scratch copy must be detected, directly and through a helper call.
- Rows still close only with (E), (O) and (W) together. Hash rows need (O),
  which waits on the hash table's own decisions; types that already have an
  owner closure or ownership induction may close first.
### Auto-trait rows: the draft rule and the hash probe (owner decision of 2026-12-08, item 1)

Authority: "Owner decisions of 2026-12-08: `Send`/`Sync` direction and the
B-tree internal-children forms", item 1 (coordinator branch, `6860804`).
Status: (E) built and checked for the six hash types; (W) stopped (below);
not extended to the other 30 impl lines, because the method does not hold yet.
No row moved. No file under `src/` changed (`git diff 336ef86 -- src` is
empty).

#### Draft rule text (awaiting owner confirmation)

> `auto-trait-shadow`. A row that is an `unsafe impl Send` or `Sync` of a
> type has this basis only when all three of the following hold for the type,
> each established by its checker on the pinned source, and each checker's
> deliberate-defect controls are detected.
>
> (E) *Equivalence.* `scripts/auto_trait_shadow.py` generates a shadow of
> every struct of the domain from the census, field by field, replacing only
> the fields of the pinned table `REPLACE` (each with its reading: owner,
> shared borrow, exclusive borrow, index or marker, and a reason); a raw
> pointer field without a reading, and a reading without its field, refuse.
> For every impl, a generic assertion with exactly the impl's generics and
> `where` clause compiles (a compiler proof for every type argument), and for
> each `Send`/`Sync` bound of the impl the assertion without it fails to
> compile, unless the bound is listed in `CONSERVATIVE` with its reason, when
> it must compile. The borrow readings rest on pinned constructor signatures
> (`CONSTRUCTORS`), and a field read through one sub-field only on an access
> pin (`ACCESS`).
>
> (O) *Ownership.* The type's owner closure or ownership induction already in
> this document is cited on the row, with its instantiations; a type without
> one does not get the basis.
>
> (W) *No shared write.* A checker shows that no function reached from a
> `&self` method writes through a raw pointer of the type (raw writes, copy
> destinations, drops and frees, `&mut` made through a dereference,
> interior-mutability calls), with deliberate-defect controls.
>
> Types whose `&self` methods write through the pointer on purpose (the
> atomic counters of `Strong` and `Weak` over `AtomicCount`) do not fit (W)
> and stay stated. Trusted and stated with every row: the compiler item of
> the fixed trust list (auto-trait derivation and the `Send`/`Sync` impls of
> `Box`, references and `PhantomData`).

#### (E) for the hash types: built, passes

`scripts/auto_trait_shadow.py` (domain `hash`: `hash_map.rs`,
`hash_map/iter.rs`, `hash_map/raw.rs`). The generated shadow is written to
`target/verification/auto-trait-shadow/hash/positive.rs`, compiled with
`rustc` 1.95.0 against the library built as an rlib.

| Table | Entries |
| --- | --- |
| `REPLACE` | `RawTable.ctrl` -> `Box<[(K, V)]>` (owner); `Iter.scan` -> `&'a RawTableShadow<K, V>` (shared); `IterMut.scan` -> `&'a mut RawTableShadow<K, V>` (exclusive); `IterMut.marker` -> `PhantomData<&'a mut (K, V)>` (marker; the product marker `(&'a K, &'a mut V)` would need `K: Sync`, the impl has `K: Send` as std's `IterMut`); `IntoIter.scan`, `Drain.scan`, `ExtractIf.scan` -> `usize` (index into the owned or borrowed table); `Drain.map`, `ExtractIf.map` -> `&'a mut RawTableShadow<K, V>` (exclusive, with the access pin) |
| `CONSTRUCTORS` | `Iter::new(table: &'a RawTable<K, V>)`, `IterMut::new(table: &'a mut RawTable<K, V>)`, `Drain::new(map: &'a mut HashMap<K, V, S, P>)`, `ExtractIf::new(map: &'a mut HashMap<K, V, S, P>, predicate: F)` |
| `ACCESS` | `Drain.map` and `ExtractIf.map` are reached only as `.map.table` (every root in the census of the domain) |
| `CONSERVATIVE` | the `P: Send` and `P: Sync` bounds of `Drain` and `ExtractIf` (4): the shadow does not need them; the product keeps them |

Shadow structs that no longer name a type parameter (`S` and `P` of `Drain`
and `ExtractIf`) carry `PhantomData<fn() -> (S, P,)>`, which is `Send` and
`Sync` for every argument.

| Check (2026-12-08) | Result | Time |
| --- | --- | ---: |
| positive assertions, 12 impls | compile | 8 s with the library build |
| negative variants, one per needed `Send`/`Sync` bound | 32 of 32 fail to compile | |
| conservative variants | 4 of 4 compile | |
| controls (`--controls`) | 7 of 7 detected: a raw pointer field added to `Iter` (refused); `V: Send` removed from the `HashMap` impl (positive fails); the `Iter` reading changed to exclusive (positive fails); `self.map.hasher` read in `Drain::drop` (access pin refuses); `IterMut::new` taking a shared borrow (constructor pin refuses); a reading without its field (refused); a needed bound listed as conservative (its variant fails) | 21 s |
| `test_verify.py`, new test `test_auto_trait_shadow_generation_refuses_unread_pointers_and_stale_readings` | OK | under 1 s |

What (E) does not establish: that each raw pointer is used only as its
reading says ((O)), and that no shared method writes through it ((W)).

#### (O) for the hash types: no owner closure

The hash table has no owner closure or ownership induction in this document
(unit 5 questions 1 and 2 are undecided). Under the draft rule the 12 hash
rows cannot close, whatever (E) and (W) give.

#### (W): stopped

The owner asked for "the same kind of pinned writer-set scanner as the
existing ones". A syntactic census was built for it
(`tools/panic-audit/src/bin/shared_access.rs`: per function the receiver,
parameters, output type, calls with their receiver chains, bindings, returns
and every write with the roots of its destination) and a forward taint check
over it (`scripts/shared_writes.py`: taint from every `&self` method,
field-sensitive roots, return summaries, freshness of constructors, type
inference from struct fields and outputs). Neither is wired into any check;
both are exploratory and committed as such (`ffc5a20`).

It does not hold. On the whole crate, and then limited to the hash files,
the check reports findings that are not real; on the hash files, after the
refinements, 6 violation candidates and 100 boundary entries remain. Every
one traced so far comes from a method call whose receiver type the text
cannot infer (a closure parameter, an iterator adapter, a `Formatter`
builder chain, a call through a generic bound), so the call is resolved by
name to every crate method of that name: for example `Iter::fold` resolved
to `Drain::fold`, which reaches `RawTable::set_control`. Each further
heuristic (cutting generic or external receivers, typing external results,
module scoping) would be a new approximation that the rule would have to
trust; together they are not "the same kind of" scanner as the existing
writer-set scanners, which pin a closed set of sites rather than resolve
calls.

A precise check needs the types and the resolved callees, which the
compiler has. Options, for the owner:

1. a (W) checker over the compiler's MIR (the pinned nightly toolchain that
   Kani already uses, `-Zunpretty=mir`): every call is resolved, every local
   has its type, and taint follows only pointer- and reference-typed values;
   still a pinned text scanner, of the compiler's output instead of the
   source;
2. the syntactic check with the approximations named above made explicit
   rule text, and a pinned, reviewed list of the sites it cannot resolve;
3. another form the owner prefers.

#### Not done

The other 30 impl lines (`boxed.rs`, `boxed/slice.rs`, `btree_map*`,
`deque.rs`, `shared.rs`, `string/edit.rs`, `vec.rs`) were not shadowed and
their rows were not touched: the coordinator's instruction extends the
method only if it holds for the hash types.

### Auto-trait rows: (W) on MIR, and (E) and (W) for the owners with (O) (2026-12-08)

Authority: "Auto-trait rows: owner decision on the form of (W)" (coordinator
branch, `baad73c`, option a). Status: (E) and (W) are built and pass for the
six hash types and for the four types that already have (O); the rule text
below is a draft for the owner. No row moved. This step changed no file
under `src/`: `git diff baad73c -- src` is empty (the `src/` changes since
`336ef86` are other units' proof files merged from the coordinator branch).

#### Rule text (draft, awaiting owner confirmation)

> `auto-trait-shadow`. A row that is an `unsafe impl Send` or `Sync` of a
> type has this basis only when (E), (O) and (W) hold for the type, each
> established by its checker on the pinned source and toolchain, and every
> deliberate-defect control of each checker is detected.
>
> (E) *Equivalence* (`scripts/auto_trait_shadow.py`, a domain per group of
> types). The shadow of every struct of the domain is generated from the
> census field by field; only the fields of the domain's pinned table
> `replace` are replaced, each with a reading (owner, shared borrow,
> exclusive borrow, index or marker) and a reason. A raw pointer field
> without a reading, and a reading without its field, refuse. For every impl,
> a generic assertion with exactly the impl's generics and `where` clause
> compiles (the compiler decides it for every type argument); for each
> `Send`/`Sync` bound, the assertion without it fails to compile unless the
> bound is listed as conservative with a reason, when it must compile.
> Borrow readings rest on pinned constructor signatures, and a field read
> through one sub-field only on an access pin.
>
> (O) *Ownership.* The row cites the type's owner closure
> (`scripts/owner_closure.py`) or ownership induction
> (`scripts/charge_closure.py`), with its instantiations. A type without one
> does not get the basis.
>
> (W) *No shared write* (`scripts/shared_writes_mir.py`). On the MIR text of
> the unchanged product source, produced by the pinned nightly toolchain with
> the recorded flags, no function reached from a method whose `self` is `&T`
> writes through a value derived from a raw pointer field of `T`. Taint kinds:
> ROOT (a reference to the shared object or to a sub-struct of it that holds a
> raw pointer; its other fields are not sources), PTR (a pointer or reference
> into the pointed-to memory), HOLDER (a local value holding copies, such as
> an iterator or closure), INT (an address laundered through a transmute or a
> provenance cast; back to PTR when cast or transmuted to a pointer). A write
> is a store through a dereference of PTR or ROOT, a `&mut` made through one,
> a `copy_nonoverlapping` destination, a `drop` in place, or a call of the
> pinned table `CORE_WRITES` (raw writes, copies, drops, frees, `Cell`,
> atomics) on such a value. Calls are followed by their resolved callee
> (crate functions, closures with type-parameter substitution, trait impls by
> self type, trait and receiver form, every crate impl of a sealed crate
> trait, and the receiver-compatible trait methods of a crate type that core
> calls back). A call of a crate trait that users can implement, or of a core
> impl on a type parameter or a slice of one, with a tainted argument is
> recorded as `parameter-code`: the value is the type parameter's own, and
> its writes are bounded by the impl's bound on that parameter ((E)). Any
> other call that receives a tainted value (an external function outside the
> pinned tables `CORE_WRITES`, `CORE_READS` and `CORE_PASS`, a function
> pointer, a trait object, or a path that does not resolve) is `unresolved`
> and fails the check.
>
> Types whose `&self` methods write through the pointer on purpose (the
> counters of `Strong` and `Weak`) fail (W) and stay stated. Trusted and
> stated with every row: the compiler item of the fixed trust list (auto-trait
> derivation; the MIR the pinned compiler prints for the source; the
> documented behaviour of the `core` and `alloc` functions of the three
> tables).

#### Results

| Type | Impl lines | (E) | (W) entries / contexts | (W) | `parameter-code` | (O) |
| --- | --- | --- | --- | --- | ---: | --- |
| `HashMap` | `hash_map.rs:51`, `52` | pass | 18 / 53 | pass | 11 | none |
| hash `Iter` | `hash_map/iter.rs:191`, `192` | pass | 6 / 6 | pass | 0 | none |
| hash `IterMut` | `193`, `194` | pass | 6 / 6 | pass | 0 | none |
| hash `IntoIter` | `259`, `260` | pass | 6 / 6 | pass | 0 | none |
| hash `Drain` | `432`, `433` | pass | 6 / 6 | pass | 0 | none |
| hash `ExtractIf` | `478`, `482` | pass | 2 / 2 | pass | 0 | none |
| `Vec` | `vec.rs:93`, `94` | pass | 29 / 50 | pass | 15 | owner closure (`owner_closure.py`, `Vec`), charge closure (`Vec`) |
| `VecDeque` | `deque.rs:36`, `40` | pass | 36 / 58 | pass | 12 | owner closure (`VecDeque`), charge closure (`VecDeque`) |
| `Box` | `boxed.rs:229`, `232` | pass | 39 / 51 | pass | 6 | charge closure (`Box`) |
| boxed slice `IntoIter` | `boxed/slice.rs:275`, `277` | pass | 4 / 4 | pass | 0 | charge closure (`IntoIter`) |
| `Strong` over `AtomicCount` | `shared.rs:572`, `578` | not built | 32 / 63 | **fail**: `fetch_add`, `fetch_sub`, `compare_exchange` on the counters, `Cell::set` of `LocalCount` (the method is generic in the counter), `core::ptr::addr_eq` unresolved | 19 | (stays stated) |
| `Weak` over `AtomicCount` | `shared.rs:584`, `590` | not built | 9 / 21 | **fail**: `compare_exchange`, `Cell::set`, `addr_eq` | 0 | (stays stated) |

The `parameter-code` entries are, for the collections, the user's `Eq`,
`Hash`, `Borrow`, `Debug`, `TryClone` and `TryCloneIn` of `K`, `V` and `T`,
and the user's closures (`fold`, `partition_point`, `binary_search_by`),
each given a reference into the storage. The failure of `Strong` and `Weak`
on product code that does write through `&self` is the expected outcome and a
check of the checker on real code.

If the owner confirms the rule, the 8 impl lines of `Vec`, `VecDeque`, `Box`
and the boxed slice `IntoIter` meet (E), (O) and (W). The 12 hash lines meet
(E) and (W) but not (O). Those rows are bound by other units' binding
scripts; they were not rebound here.

#### Controls

(W), each in a scratch copy of the product, its MIR rebuilt, the type
expected to fail (9 of 9 detected):

| Control | Defect | Detected as |
| --- | --- | --- |
| `hash-direct-write` | `HashMap::len` writes through `self.table.ctrl` | violation in `len` |
| `hash-helper-write` | `HashMap::capacity` passes `self.table.ctrl` to a helper that writes | violation in the helper `poke` |
| `hash-unresolved-call` | `HashMap::is_empty` passes the pointer to `core::ptr::addr_eq` (not in the tables) | unresolved |
| `hash-integer-round-trip` | `HashMap::len` transmutes the pointer to `usize`, casts it back and writes | violation in `len` |
| `iter-direct-write` | hash `Iter::size_hint` writes through `self.scan.ctrl` | violation |
| `vec-direct-write` | `Vec::capacity` writes through `self.ptr` | violation |
| `vec-closure-write` | `Vec::is_empty` writes through `self.ptr` inside a closure it calls | violation in the closure |
| `deque-helper-drop` | `VecDeque::len` passes `self.ptr` to a helper that drops in place | violation in the helper |
| `box-direct-write` | `Box::deref` writes through `self.ptr` | violation |

(E): hash domain 7 of 7 (above), owner domain 3 of 3: a raw pointer field
added to `VecDeque` (refused), `T: Sync` removed from the `Vec` `Sync` impl
(positive fails), the `Vec` reading changed to a shared borrow (positive
fails). Owner domain: 8 positive assertions compile; 20 of 20 negative
variants fail to compile; no conservative bound.

#### What the checks do not establish

- (W) reads the MIR of the host target (`x86_64-unknown-linux-gnu`) with the
  default features; code under other `cfg`s (the aarch64 NEON group kernels,
  the Windows, Apple and BSD entropy sources) is not in this MIR. Their
  `&self` paths are the same group loads and calls; they were not checked.
- The analysis is flow-insensitive within a function (a local is tainted if
  any assignment taints it) and keys function contexts by the tainted
  parameters; it over-approximates and has passed only after the refinements
  recorded above.
- `parameter-code` is not a pass of the type parameter's code; it is where
  the rule relies on the impl's bounds.
- A value read out of the memory by `ptr::read` and dropped is a copy; its
  ownership is (O), not (W).

The exploratory source-text tools (`tools/panic-audit/src/bin/shared_access.rs`,
`scripts/shared_writes.py`) are superseded by the MIR check and are not wired
into any check.

#### Checks (2026-12-08, this tree, one at a time)

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/shared_writes_mir.py --controls` (fresh MIR; `rustc 1.100.0-nightly (8925ea358 2026-08-20)`, toolchain `nightly-2026-08-21`, flags `-Zunpretty=mir -Ztrim-diagnostic-paths=no`; 3,268 functions) | 10 types pass; 9 of 9 controls detected | 1 min 6 s |
| the same MIR, `--types shared::Strong shared::Weak` | both fail (counter writes, `addr_eq`), as expected | under 10 s |
| `python3 scripts/auto_trait_shadow.py --domain hash --controls` | pass; 12 positive, 32 of 32 negative, 4 of 4 conservative; 7 of 7 controls | 15 s |
| `python3 scripts/auto_trait_shadow.py --domain owned --controls` | pass; 8 positive, 20 of 20 negative; 3 of 3 controls | 9 s |
| `python3 scripts/test_verify.py` | 115 tests OK (new: `test_shared_writes_mir_finds_a_shared_write_through_the_pointer`) | 6 min 35 s |
| `bash scripts/verify.sh` (quick) | PASS (runner, format, tests, clippy all features and core) | 7 min 8 s |
| `bash scripts/verify.sh --check docs` | PASS (run before this table was added) | under 1 min |

Not run: `scripts/source_certificate.py` (no row changed), Miri, the link
profiles.


### Composition of the credit and allocation closures (owner decisions of 2026-12-08)

Records on `claude/busy-turing-9o50cg`: the composition and its five
conditions (`699434f`), question A, the three inline `finish` sites
(`07fe4e4`), and question B, the `from_raw` sources (`cffb6b5`). This step
implements all three. No product file changed: under `src/` only `cfg(kani)`
proof files differ from `336ef86` (`src/shared/handle_proofs.rs` is new, and
the credit harness of the cyclic constructors has one more assertion).

**Basis.** `pinned-handle-induction+trust`, its own name, counted separately,
not a solver proof. The `+trust` form is used for every row: a handle may
have been rebuilt by a user call of the public unsafe `from_raw` (question B,
source 1; item `public-unsafe-caller`, the credit clause pinned in the
`# Safety` text by `credit_closure.TRUST_DOCS`). The plain form is never
granted. The checker is `scripts/handle_closure.py`;
`premise_status.handle_basis` grants a row its basis only while the marker
`handle-closure:checked` (added by the certificate after the checks pass),
the markers of the credit and allocation closures, and every harness and Kani
control of the three closures are in the verified set (`handle_closure.needed`).

**The five conditions, as implemented.**

| Condition | Implementation | Pins | Controls |
| --- | --- | --- | --- |
| 1. Writer set of the handle pointer | the 14 handle pointer sources of the scanner inventory (literals of `Strong`/`Weak` and assignments of a handle) pinned in `SOURCES` and classified: 2 `finish` (the guard method and `*this = a.finish(ptr)`), 4 copies of a live handle, 5 inline `finish` writes at the 3 sites of question A, 2 `from_raw` literals (question B), the empty `Weak::new`; every one of the 13 `finish` calls has its argument defined from its own guard's `ptr` by a pinned statement (`FINISH`) | `SOURCES`, `COPIES`, `FINISH`, `INLINE` (fragments in order, one `forget(a)`, no use of the guard after it to the end of its region), `FROM_RAW` (the 10 library casts, by text) and `FROM_RAW_COUNTS` (the number of `from_raw` calls per shared file) | text: a handle from another source; a handle pointer offset; a `finish` argument offset; the inline `forget` moved; the inline pointer from another source; the guard used after the `forget`; the publication before the write; a new library `from_raw` caller; a cast differing from its pin; table: an entry without a site, a `from_raw` source elsewhere, an inline source outside the three |
| 2. Liveness | the credit closure is checked on the same source: its marker, 15 harnesses and 8 Kani controls are required | (those of the credit closure) | (those of the credit closure) |
| 3. Initialization (the two cyclic rows) | the pinned credit harness `credit_cyclic_constructors_publish_one_strong_credit` asserts, in both cyclic branches, that the construction weak cannot upgrade during the callback (the assertion added to the `try_init_cyclic_in` branch in this step); the publication follows the write or `slot.finish()` (`INLINE` order) | `NO_UPGRADE` counted twice in the pinned item | Kani: `handle-cyclic-read-before-initialization` (publication moved before the callback in `try_init_cyclic_in`) |
| 4. Product-defect controls | 12 Kani controls, each a failed property check of its harness (none on an unwinding bound) | `KANI_CONTROLS` | `handle-payload-offset` (`get_mut` one byte off), `handle-cyclic-read-before-initialization`, `handle-make-mut-copy-shifted`, and one per library cast: `cast-into-slice-offset`, `cast-try-into-array-length` (the length check `>` instead of `!=`), `cast-into-bytes-offset`, `cast-assume-init-offset`, `cast-assume-init-slice-offset`, `cast-downcast-offset`, `cast-decrement-offset`, `cast-rc-unsize-offset`, `cast-rc-weak-unsize-offset` |
| 5. Report | `pinned-handle-induction+trust` in `premise_status.DISPOSITIONS` and `NAMED_BASES` | | |

`pin_rc_unsize` has no cast of its own (it moves the handle out of and back
into `Pinned` and uses `rc_unsize`); its text is pinned and the harness runs
it, and the `rc_unsize` control covers its cast. The Arc macros
`arc_unsize` and `arc_weak_unsize` are pinned as Arc and are not sources of
the Rc induction.

**Harnesses** (`shared::proofs::handle::`, 7 of 7 verified, 9 of 9 covers;
plus the credit and allocation harnesses the rows name):

| Harness | Instantiation | Runs |
| --- | --- | --- |
| `handle_get_mut_writes_the_payload_place` | `u64`, a 64-aligned type | `get_mut` with no other handle, a second strong or a weak; `as_ref` |
| `handle_consuming_functions_read_the_payload_place` | `u64`, a 64-aligned type | `try_unwrap`, `into_inner`, the last release (`drop_slow`) |
| `handle_make_mut_moves_the_payload_bytes` | `u64` | the move branch of `try_make_mut` |
| `handle_init_slice_writes_every_element` | `[u64]` of every length 0 to 2 | `try_init_slice_in` |
| `handle_slice_casts_keep_the_payload_place` | `[u64; 2]`, `[u64]` of length 1 and 2, `str` `"ab"` | `into_slice`, `try_into_array` (accepted and refused), `into_bytes` |
| `handle_assume_init_keeps_the_payload_place` | `u64`, `[u64]` of length 2 | both `assume_init` after writes through `get_mut` |
| `handle_unsizing_and_raw_casts_keep_the_payload_place` | `u64` as `dyn Any` | `rc_unsize`, `rc_weak_unsize` and upgrade, `downcast` (refused and accepted), `into_raw` and `decrement_strong_count`, `pin_rc_unsize` |

**Rows moved** (12; every old disposition premise-stated-not-proved):

| Contract | Site | Function | New disposition | Instantiation |
| --- | --- | --- | --- | --- |
| `shared_value_caller` | `src/shared.rs:274` | `Strong<T,C,P>::try_new_cyclic_in` | `pinned-handle-induction+trust` | T = u64; Rc, Unmetered |
| `shared_value_caller` | `src/shared.rs:301` | `Strong<T,C,P>::try_init_cyclic_in` | `pinned-handle-induction+trust` | T = u64; Rc, Unmetered |
| `shared_value_caller` | `src/shared.rs:329` | `Strong<T,C,P>::try_unwrap` | `pinned-handle-induction+trust` | T = u64 and a 64-aligned type; Rc, Unmetered |
| `shared_value_caller` | `src/shared.rs:346` | `Strong<T,C,P>::into_inner` | `pinned-handle-induction+trust` | T = u64 and a 64-aligned type; Rc, Unmetered |
| `shared_value_caller` | `src/shared.rs:410` | `Strong<T,C,P>::get_mut` | `pinned-handle-induction+trust` | T = u64 and a 64-aligned type; Rc, Unmetered |
| `shared_value_caller` | `src/shared.rs:453` | `drop_slow` | `pinned-handle-induction+trust` | T = u64 and a 64-aligned type; Rc, Unmetered |
| `shared_value_caller` | `src/shared/traits.rs:18` | `Strong<T,C,P>::as_ref` | `pinned-handle-induction+trust` | T = u64 and a 64-aligned type; Rc, Unmetered |
| `shared_value_caller` | `src/shared/value.rs:118` | `Strong<T,C,P>::try_make_mut` | `pinned-handle-induction+trust` | T = u64; Rc, Unmetered |
| `shared_bytes_copy_caller` | `src/shared/value.rs:136` | `Strong<T,C,P>::try_make_mut` | `pinned-handle-induction+trust` | T = u64; Rc, Unmetered |
| `shared_value_caller` | `src/shared/value.rs:151` | `Strong<T,C,P>::try_make_mut` | `pinned-handle-induction+trust` | T = u64; Rc, Unmetered |
| `shared_prefix_driver` | `src/shared/value.rs:222` | `Strong<[T],C,P>::try_init_slice_in` | `pinned-handle-induction+trust` | [u64] of every length 0 to 2; Rc, Unmetered |
| `shared_payload_extent` | `src/shared/value.rs:224` | `Strong<[T],C,P>::try_init_slice_in` | `pinned-handle-induction+trust` | [u64] of every length 0 to 2; Rc, Unmetered |

The group was counted as 13 in an earlier report; the correct number is 12.

**Machine code.** The eight benchmark executables of `tools/throughput-analysis`
(`deque`, `jzap-throughput-analysis`, `string`, `binary_heap`,
`scratch_slice`, `shared`, `arc_scenarios`, `from_box`) built with
`RUSTFLAGS="-C symbol-mangling-version=v0"` from `git archive 336ef86` and from
this tree in two directories of equal path length: 691, 834, 706, 645, 573,
844, 723 and 705 function bodies, 0 different
(`tools/perf-audit/codegen_diff.py`). The files differ as bytes across the two
directories; this tree rebuilt in the base directory after `cargo clean`
gives all eight byte-identical to the base build. The first attempt of this
comparison failed to build (the benchmark's dependencies were not fetched for
`--offline`); it was rerun after `cargo fetch`.

**Checks** (this tree, one at a time):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/handle_closure.py --controls --kani --kani-controls` | 14 sources, 3 inline sites, 10 casts, 12 rows; 7 of 7 harnesses, 9 covers; 12 controls refused; 12 Kani controls detected | 3 min 8 s |
| `python3 scripts/verify_shared.py --kani --mutations` | PASS, exit 0: 187 bindings; model 462 verified and 0 errors; Kani 52 of 52 under `shared::proofs::`, 2 of 2 budget, 6 of 6 reduced-count; credit 15, allocation 10 and 1, handle 7 again by exact name; Kani controls 8, 9 and 12 detected; 34 Verus and compiled controls detected | 24 min 25 s |
| `python3 scripts/test_verify.py` | 114 tests OK | 7 min 7 s |
| `bash scripts/verify.sh` (quick) | PASS | 7 min 26 s |
| `python3 scripts/check_unsafe_inventory.py` | OK, 608 blocks | |
| machine code (above) | 0 different function bodies in 8 executables; byte-identical in the same directory | |

Not run: `scripts/source_certificate.py` (its new lines that add the marker
and the controls of the shared summary were not executed), Loom, Miri,
`owner_closure.py --controls`, `verify_deque.py`.

**Unit counts** (shared bindings under `src/shared.rs` and `src/shared/`;
verified set from the `verify_shared.py --kani --mutations` summary above):

| Disposition | `336ef86` | Now |
| --- | ---: | ---: |
| solver-and-source-connected | 13 | 21 |
| `trust-boundary` | 0 | 10 |
| `pinned-credit-induction+trust` | 0 | 26 |
| `instantiated-kani` | 0 | 1 |
| `instantiated-kani+local` | 0 | 31 |
| `pinned-handle-induction+trust` | 0 | 12 |
| premise-stated-not-proved | 121 | 33 |
| total | 134 | 134 |

94 rows moved against `336ef86` (88 under `src/shared*`, 6 under
`src/budget*`). The certificate was not run.

**Rows left stated (33).**

- The 14 `AtomicCount` bodies (owner decision on question 3).
- The 7 `shared_source_retirement` rows (`retire` and its four callers,
  `LocalCount::retire`, `AtomicCount::retire`): they need
  `Layout::for_value(..).size() <= isize::MAX` at retirement, which no approved
  rule gives here.
- The typed transfers bound to `shared_typed_transfer` or
  `shared_payload_extent` (`downcast`, the two `assume_init`, `try_into_array`,
  `try_default`) and the Rc macro rows (`rc_unsize`, `rc_weak_unsize`,
  `pin_rc_unsize` twice): their contracts state the transfer of a credit with a
  type change. The composition decision covers the 12 rows of group (a); these
  rows were not in it, though the harnesses and pins of question B now cover
  their casts. Moving them is a further question for the owner.
- The Arc macro rows (`arc_unsize`, `arc_weak_unsize`, `pin_arc_unsize`
  twice).

#### Merge of the unit 6 handle induction: coordinator verification (2026-12-08)

`claude/i16-shared` at `e1c96d3` was merged in `d384b08` (labelled WIP).
Under `src/` only `cfg(kani)` proof files changed (`src/shared/handle_proofs.rs`
new, its include in `src/shared/proofs.rs`). Run by the coordinator on
`d384b08`, one after another:

| Check | Result |
| --- | --- |
| machine code of the five product binaries against `72c1872` | same 691/834/706/645/573, different 0 |
| `python3 scripts/handle_closure.py --controls --kani --kani-controls` | pass |
| `python3 scripts/verify_shared.py --kani --mutations` | pass |
| `python3 scripts/test_verify.py` | 114 tests OK |
| `python3 scripts/charge_closure.py --controls`, `check_unsafe_inventory.py` | pass |
| certificate recount (local; the fresh `shared` summaries, the others reused) | below |

Not run: `scripts/source_certificate.py`, Loom, Miri.

Recount: `pinned-handle-induction+trust` 0 to 12, `premise-stated-not-proved`
599 to 587. The 8 typed-transfer and Rc macro rows outside the decision's 12
stay stated until the owner decides on them.

#### Auto-trait rows: the basis `auto-trait-shadow` confirmed by the owner (2026-12-09)

The hash unit built (E) and (W) (branch `claude/i16-hash` at `194d052`, not
yet merged) and found that the impl rows of `Vec` (`vec.rs:93`, `94`),
`VecDeque` (`deque.rs:36`, `40`), `Box` (`boxed.rs:229`, `232`) and the boxed
slice `IntoIter` (`boxed/slice.rs:275`, `277`) meet (E), (O) and (W).

**The argument, as explained to the owner.** An `unsafe impl Send/Sync` is
needed because the type holds a raw pointer, for which the compiler does not
derive the auto traits. The rows reduce the type to one whose auto traits the
compiler does derive: `Vec<T>` behaves, for threads, as `Box<[T]>` (and `Box`
as `Box<T>`). Three mechanical steps establish the reduction:

| Step | What it shows | How | The hole it closes |
| --- | --- | --- | --- |
| (E) | with the raw pointer replaced by its owning reading, the compiler derives exactly the impl's bounds | generic assertions under the impl's `where` clause (every type argument); each bound removed fails to compile | a wrong or missing bound |
| (O) | the pointer is used as a unique owner: allocated by the library, not shared, released once | the type's existing owner closure and charge closure, cited per row | a second owner of the memory |
| (W) | no method reached from `&self` writes through the pointer | `scripts/shared_writes_mir.py` on the MIR of the pinned toolchain | concurrent writes through a shared `&T` |

Evidence that the checks refuse defects: 9 (W) controls and 3 (E) controls of
the owner domain detected (an `&self` write directly, through a helper,
inside a closure, through an integer round trip, a drop in place through a
helper; a raw pointer field added; a bound removed; a reading changed), and
the product types `Strong`/`Weak` over the atomic counters fail (W) as they
must.

Stated limits, printed with every row: this is a reduction argument, not a
direct proof of concurrent executions; trusted are the compiler item (the
auto-trait derivation, the MIR the pinned compiler prints) and the documented
behaviour of the `core` and `alloc` functions of the three pinned tables;
user code that takes the pointer out through a public `unsafe` or raw-pointer
API is the user's responsibility; `parameter-code` (user `Eq`, `Hash`,
closures and the like given a reference into the storage) relies on the
impl's bounds, which Rust enforces.

The owner's answer, in the owner's words: "오케이 문서화하고 인정해" (okay,
document it and accept it). The basis name is `auto-trait-shadow`, with the
rule text of the hash unit's draft and these two conditions, both required
before any row moves:

1. **Targets.** (W) is run on the MIR of the host target and also attempted
   for other targets (at least `aarch64-unknown-linux-gnu`,
   `x86_64-pc-windows-msvc`, `aarch64-apple-darwin`) with `--target`; each
   target that is not run, or fails to produce MIR, is printed with the rows
   as unverified, per the cross-platform instruction.
2. **`drop` of a value read out of the memory.** A `drop` (or any consuming
   use) of a value obtained by `ptr::read` or a copy out of memory reached
   through the pointer, on a path from `&self`, is a (W) violation, not a
   copy; a control for it must be detected; any current site that the change
   flags is reported before rows move.

Rows of types without (O) (the hash types today) do not take the basis. The
`Strong`/`Weak` rows stay stated.

#### Auto-trait rows: the two conditions of the owner's acceptance, implemented (2026-12-09)

Branch `claude/i16-hash`. Checker `scripts/shared_writes_mir.py`. No product
file changes by this step (`git diff 7fbd2dc -- src` is empty; `7fbd2dc` is the merge of the coordinator head). No row moved: condition
2 flags one current site, reported below before any row moves.

**Condition 1 (targets).** `TARGETS` lists the host `x86_64-unknown-linux-gnu`
and `aarch64-unknown-linux-gnu`, `x86_64-pc-windows-msvc`,
`aarch64-apple-darwin`. Each target's MIR is built with `--target` on the
pinned nightly. A target that is not run (`--targets` leaves it out) or that
produces no MIR is printed as `UNVERIFIED`, together with every checked type.
All four targets were installed and produced MIR in this run.

**Condition 2 (`drop` of a value read out of the memory).** A value is
*read out* when it comes from memory reached through the pointer (taint kind
`PTR`), or from a whole-object read of the shared object (`ROOT`), on a path
from `&self`. Three forms count:

- a call in the pinned table `READ_OUT` (`ptr::read`, `read_unaligned`,
  `read_volatile` in all three spellings, `MaybeUninit::assume_init_read`,
  `ManuallyDrop::take`, `mem::transmute_copy`);
- a `copy` or `move` of a dereference of a `PTR` local (the inlined form of a
  read);
- a `COPY_INTO` call (`copy`, `copy_nonoverlapping`, `copy_to*`) from a
  tainted source into a local.

A *consuming use* of such a value is a violation. That is a `move` or `copy`
operand of it (optimized MIR prints a last use as `copy`), a `drop` of it, or
returning it in `_0`. It is a violation only when the value's type may own a
resource (`may_drop`). Types that may not own one: primitives, references, raw
pointers, `NonNull`, `NonZero`, `MaybeUninit`, `ManuallyDrop`, `PhantomData`,
`Layout`, and crate types that are `Copy` (derived or implemented, scanned
from the source). Type parameters and unknown types count as owning.
`core::mem::drop` and `core::mem::forget` are consuming uses like any other
call.

Controls for condition 2, detected: `vec-read-drop` (a `ptr::read` of an
element passed to `mem::drop` in `Vec::len`) and `deque-read-scope-drop` (a
`ptr::read` bound in `VecDeque::is_empty` and dropped at scope end). Control
detection is now relative to the unchanged source. A control counts as
detected only when it adds a violation or unresolved call that the unchanged
source does not have, compared without positions and local numbers. All 11
controls were detected. The unit test
`test_shared_writes_mir_condition_two_flags_consumed_read_out_values` covers
the forms above and the non-violations: a `Copy` element, a copy of a field
of the shared object itself, and an unconsumed read.

**Site flagged (reported before rows move).** `boxed.rs:152`, in
`TryClone for Box<T, P>::try_clone(&self)`, does
`ptr.as_ptr().write(self.ptr.as_ptr().read())` under `T::copy_witness()`. A
`T` read out of the shared allocation is moved into the new allocation. The
rule flags this on all four targets, so `Box` fails (W).

Not flagged by the rule's wording, and reported with it: `Vec::try_clone`
(`vec.rs:574`-`583`) and `VecDeque::try_clone` (`deque/traits.rs:92`) make
the same bitwise duplication under the copy witness. They do it with
`copy_nonoverlapping` straight into the new allocation, so no value is read
out into a local and consumed on the `&self` path.

| Type | x86_64 Linux | aarch64 Linux | x86_64 Windows MSVC | aarch64 Apple |
| --- | --- | --- | --- | --- |
| `Vec` | PASS | PASS | PASS | PASS |
| `VecDeque` | PASS | PASS | PASS | PASS |
| boxed slice `IntoIter` | PASS | PASS | PASS | PASS |
| `Box` | FAIL (condition 2, `boxed.rs:152`) | FAIL (same) | FAIL (same) | FAIL (same) |
| `HashMap` | PASS | FAIL: 11 unresolved NEON intrinsics (`core::arch::aarch64`) | PASS | FAIL: same as aarch64 Linux |
| hash iterators (5 types) | PASS | PASS | PASS | PASS |

The hash types have no (O), so they do not take the basis whatever the (W)
result.

Checks run for this step (source at the merge `7fbd2dc`, checker at this
commit):

| Check | Result |
| --- | --- |
| `python3 scripts/shared_writes_mir.py --controls` (4 targets, 11 controls) | ran; table above; 11/11 controls detected |
| `python3 scripts/auto_trait_shadow.py --domain owned --controls` | PASS (8 positive, 20 negative, 3 controls) |
| `python3 -m unittest test_verify` (in `scripts/`) | 117 OK |
| `RUSTUP_TOOLCHAIN=1.95.0 bash scripts/verify.sh` (quick) | PASS |
| `bash scripts/verify.sh` (quick) on the shell's default `stable` 1.97 | FAIL in `clippy-all` (`question_mark` in `btree_map/view/bplus/fixed.rs`, unchanged file): not the pinned toolchain, recorded, not counted |

Not run: `scripts/source_certificate.py` (no row changed), Kani, Verus, Miri,
the link profiles.

#### Auto-trait rows: the copy-witness exemption of condition 2 accepted by the owner (2026-12-09)

The hash unit implemented both conditions (branch `claude/i16-hash` at
`a324865`, not yet merged): MIR was produced for all four targets, and 11/11
(W) controls were detected, including the new `vec-read-drop` and
`deque-read-scope-drop`. Condition 2 flagged one current site,
`src/boxed.rs:152`. In `TryClone for Box<T, P>::try_clone(&self)`, under
`T::copy_witness()`, the line is `ptr.as_ptr().write(self.ptr.as_ptr().read())`.
Because of it, `Box` failed (W) on all four targets. `Vec::try_clone`
(`vec.rs:574-583`) and `VecDeque::try_clone` (`deque/traits.rs:92`) do the
same bitwise duplication under the copy witness. They do it with
`copy_nonoverlapping`, so the wording did not flag them. As condition 2
requires, the hash unit moved no rows and reported the site.

**Why the site does no harm, as explained to the owner.** A `CopyWitness<T>`
can only be constructed for `T: Copy` (`src/clone.rs:26`, `CopyWitness::new`).
`for_array` extends it to arrays of such types, and nothing else constructs it
from safe code. A `Copy` type has no drop glue, so a bitwise duplicate cannot
cause a double drop or a second owner. The value read out is written into a
fresh exclusive allocation, and the source is not written.

The owner's answer, in the owner's words: "인정으로하고" (accept it).
Condition 2 therefore gains one exemption:

- A value read out of pointer-reached memory on an `&self` path is not a
  violation when the read is guarded by a `copy_witness()` of the read type
  (a `CopyWitness<T>`, constructible only for `T: Copy` and arrays of it).
  The exemption covers the bitwise read and its write into storage the method
  exclusively owns. It does not cover a write through the shared pointer.
- (W) must print every exempted site with the row, so the exemption is
  visible and is not silent.
- A control that consumes a read-out value of a non-`Copy` type, placed on a
  path without the witness guard, must still be detected.

With this, `Box` (`boxed.rs:229`, `232`) rejoins the candidates. The six rows
that already pass (`vec.rs:93`, `94`; `deque.rs:36`, `40`;
`boxed/slice.rs:275`, `277`) may be wired after the exemption, its printing
and its control are in place. No row has moved yet. Coordinator verification
follows the merge.

#### Owner decisions of 2026-12-09: a `cfg(kani)` function contract on `node.rs`, and the remaining Rc typed transfers

The owner's answer, in the owner's words: "1번2번 승인" (items 1 and 2
approved).

1. **B-tree, the `edges` function contract (approved).** The
   cfg(kani)-annotation rule of the owner approval of 2026-11-26 (issue #16,
   item 2) covers loop invariants. It is extended to one function contract on
   a product file: the contract of `node::edges` in `src/collections/btree/node.rs`.
   That contract is three `cfg_attr(kani, ..)` attributes, two `cfg(kani)`
   helpers and a `cfg(kani)` proof module holding its `proof_for_contract`
   harness. Conditions:
   - No visibility change, and no change to any item outside `cfg(kani)`.
   - The machine-code identity check (`bytecheck.sh` against `72c1872`) must
     pass after the commit. A product build must be unchanged.
   - The `proof_for_contract` harness must verify on its own before
     `stub_verified(node::edges)` is used in a sample.
   - The merge samples that use it stay samples under the draft basis
     `model-projection@sampled-kani`. This decision does not confirm that
     basis's rule text, which is still open.
   The extension covers this one contract. Another function contract on a
   product file is a new question.

2. **Rc/Arc, the 8 typed-transfer and Rc macro rows (approved).** The rows
   are `downcast`, the two `assume_init`, `try_into_array`, `try_default`,
   `rc_unsize`, `rc_weak_unsize` and `pin_rc_unsize` twice. They may take
   `pinned-handle-induction+trust`, as the 12 rows of group (a) did under
   `699434f`, `07fe4e4` and `cffb6b5`. Conditions:
   - Each row's credit transfer across the type change must be covered by a
     listed harness or pin of the composition: the conversion harnesses of
     `credit_converting_constructors_start_with_one_strong_credit` and the
     question-B pins of the casts.
   - A row that is not covered stays stated and is reported.
   - The Arc macro rows (`arc_unsize`, `arc_weak_unsize`, `pin_arc_unsize`
     twice) are not in this decision: the Arc counter rows stay stated.

#### Owner decision of 2026-12-09: the B-tree rule text (second version)

The owner's answer, in the owner's words: "이름은 알아서 적당히 정해야할 사항
5개는 권장대로 하면 될거같믄데" (choose suitable names; the five items as
recommended). Recorded as follows, against the second draft version on
`claude/i16-btree` at `80aa26b`:

- **Names.** The draft names are kept. `local-induction@projection` is for
  rows whose kernels are all covered exhaustively by Kani.
  `model-projection@sampled-kani` is for rows whose function calls an
  internal-children merge or steal. Neither name is merged into the other or
  into any existing basis.
- **Item 1 (conditions).** As drafted: condition 1 admits the pinned
  exhaustive case split with its missing-case control, and every harness has
  at least one satisfied cover. Condition 8 (samples) holds for
  `model-projection@sampled-kani` only, and samples never count toward
  condition 1. Condition 3 also pins the case predicate.
- **Item 2 (completion).** Rows of both bases are reported under their own
  names and counts and do not block completion. In the certificate summary,
  each `model-projection@sampled-kani` row is flagged "sampled" and printed
  with the campaign status (`not run`, `partial n of 3,388`, or
  `complete on <digest>`). The campaign itself runs only on a separate
  explicit owner go-ahead.
- **Item 3 (instantiation).** `K = V = ()` suffices for these rows. The
  existing `u8` kernel harnesses cover the moves of sized pairs. The
  instantiation is printed with each row.
- **Item 4 (level loops).** Each level loop is covered by three parts, each
  listed with the row: the kernels its body calls, the existing Verus
  maintained caller of one iteration with its whole-body pin, and the
  caller's premises at every iteration as a model theorem. The loop body is
  on the projection side.
- **Item 5 (map words).** An owner closure of `BTreeMap` over `root`,
  `height` and `len`, built in the existing closure mechanism.
- **Item 7 (distinct children).** "The children `0..=count` of an internal
  node are pairwise distinct" joins the node-local condition. It is an
  executable predicate in the statement file, asserted by every harness, with
  no product change.

Still required before any row moves, as the draft states:
- the mapping of each of the 221 rows to its kernels, maintained callers and
  model theorem;
- items 5 and 7 built and verified;
- the checker extended to grant the basis per row, with its controls.

No row has moved.

#### Owner decision of 2026-12-09: the storage pairing of a hash table (unit 5, question 2)

The owner's answer, in the owner's words: "승인" (approved).

Rule B pairs an owner's pointer with `layout::array::<T>(cap)`, or with the
dangling pointer when `cap == 0` or `T` is zero-sized. It is extended by the
pairing I3 of a hash table:

- For a nonempty table, `ctrl - offset` is the start of one live allocation of
  exactly `checked_layout(size_of::<(K, V)>(), align_of::<(K, V)>(), buckets)`.
  Here `offset` is the second result of that call and `buckets = mask + 1`.
- For an empty table, `ctrl` is dangling and never read.

Conditions:

- I3 gets its own model text (a `paired_table` predicate) and a lemma. The
  lemma derives `hash_table(t, mask)` (`raw_valid` of the slot array and of
  the `mask + 17` control bytes) from the allocator item, as `paired_storage`
  derives `raw_valid`.
- The extension covers this pairing only, with the zero-sized pair case
  included as a real allocation. It is not a general rule for other layouts.
- Controls: a changed offset, a changed layout and a dangling `ctrl` of a
  nonempty table must each be refused.
- The pairing has to be established at every writer of `ctrl` (the three
  literals, the whole-table moves and swaps). Until an approved closure does
  that, no row moves on the pairing alone.

Questions 1 (fixed bucket counts) and 6 (the every-word shape closure) are
still open.

#### Correction: item 2 of the B-tree rule text is under owner re-review (2026-12-09)

The coordinator put item 2 to the owner as the session's proposal ("rows of
both bases do not block completion, as with the other named bases"). That
framing omitted a recorded owner decision: the fourth set of 2026-11-30,
decision 1. It says that a row which relies on anything built here that is
not proved (such as a projection) blocks completion, and that there is no
separate non-blocking class for it. Both B-tree bases rely on a reviewed
projection (condition 4), and `model-projection@sampled-kani` also relies on
samples.

Until the owner decides again with this fact stated:
- item 2 of the subsection above has no effect;
- the rows of both bases block completion;
- the certificate implements no non-blocking effect for them.
The names and items 1, 3, 4, 5 and 7 stand.

#### Owner decision of 2026-12-09: B-tree item 2, a temporary non-blocking exception

The owner was told the omitted fact: the fourth set of 2026-11-30, decision 1,
makes a row that relies on an unproved projection block completion. The
owner's answer, in the owner's words: "비트리는 일단 안막고 투영으로 유지해봐
추후엔 막겠지만 지금 내쪽 리뷰가 한계점임 다른거 부터 잘 보는게 맞아보임"
(for now, don't block the B-tree rows and keep them on the projection; they
will block later, but my review is at its limit right now, and it seems right
to look at the other units properly first).

Recorded as follows:

- **Scope.** Rows of `local-induction@projection` and
  `model-projection@sampled-kani` do not block completion for now. This is a
  temporary exception to decision 1 of the fourth set, for these two B-tree
  bases only. Decision 1 stands for every other basis.
- **Certificate labels.** The certificate prints every such row with
  "temporary non-blocking exception (owner, 2026-12-09); relies on a reviewed
  projection". A `model-projection@sampled-kani` row also gets "sampled" and
  the campaign status.
- **Summary.** The certificate summary prints the number of rows under the
  exception separately. They are not folded into any proved count.
- **End of the exception.** The owner has said these rows will block
  completion later. The exception ends when the owner says so, and the
  coordinator raises it again when the other units are settled.

This supersedes the correction subsection above. Item 2 now has the effect
stated here.

#### Owner decision of 2026-12-09: hash table, a trial of the local-plus-model direction (replaces question 1)

The owner proposed a direction: prove small cases with Kani, then extend them
to every size with Verus. The coordinator explained what each part would be:

| Part | Tool | Status of the evidence |
| --- | --- | --- |
| (1) Writers that change one slot and its mirror (`insert_at`, `erase`, `set_control`, the per-slot steps of the iterators) | actual-Rust Kani with `mask` a free word | a solver proof, if it is feasible: the change of `len`, `growth` and the tombstone count is determined by the old and new byte of the one slot, so the whole control array is not needed. Not yet tried |
| (2) Loops over the whole table (`rehash`, `resize`, `Clear::run`, `try_clone`, the probe and scan loops) | a Verus model of the control array at every size | a model proof |
| (3) Connection of (2) to the product loops | reviewed projection with pinned source text, as in the B-tree bases | not a proof; under decision 1 of the fourth set of 2026-11-30 such rows block completion unless the owner decides otherwise |

Product-source Verus is not available for `RawTable`, because it holds a
`NonNull`. Question 6 (`cfg(kani)` loop contracts on the product loops) stays
as the alternative for part (2) that needs no projection.

The owner's answer, in the owner's words: "한번 테스트해보자이방향으로"
(let's test it in this direction). Question 1 (fixed bucket counts) is not
taken. The hash unit is asked for a trial only:

1. Try part (1) with `mask` a free word on the real product functions. Use
   the existing approved bases and mechanisms only: no product change, and
   harnesses only under `cfg(kani)`. Report time, memory, covers and
   controls.
2. Draft the scope of the Verus model for part (2) and the list of pinned
   product bodies for part (3). Don't build the full model.
3. Report and stop. No row moves, and no new basis name is granted, until the
   owner decides on the trial result.

#### Auto-trait rows: the copy-witness exemption implemented and the eight rows wired (2026-12-09)

Branch `claude/i16-hash`, after merging `7492d77` as `b6760af`. This step
changes no product file (`git diff b6760af -- src` is empty).

**Exemption (owner decision `7492d77`).** `scripts/shared_writes_mir.py`
now parses basic blocks, their successors and `switchInt` terminators.
`witness_guards` finds each `<X as TryClone>::copy_witness()` call and the
block entered only on `Some`. Two guard shapes are recognised: `is_some(&w)`
switched with arms `0` and `otherwise`, and `discriminant(w)` with arm `1`.
`dominators` computes the dominator sets from `bb0`. A consumed read-out
value is reported as `exempt`, not a violation, only when all of the
following hold:

1. the use is the value argument (index 1) of a raw write
   (`ptr::write`, `write_unaligned`, in the three spellings);
2. the write's destination is not tainted, so it is not reached from the
   shared object;
3. the value's type is the witness type `X`;
4. the guarded block dominates both the read and the write.

Any other consumption of the same value is still a violation, a drop
included.

Every exempted site is printed with the row. Today there is one:
`boxed::<impl at src/boxed.rs:118>::try_clone`, guard `bb3`, on all four
targets. `Vec::try_clone` and `VecDeque::try_clone` duplicate with
`copy_nonoverlapping` into the new allocation. They are not flagged, so they
are not exempted either.

Controls for the exemption's edge, both detected:

- `box-unguarded-read-write`: the same read and write into exclusive storage
  (`MaybeUninit::as_mut_ptr`) in `Box::deref`, without a witness guard;
- `box-guarded-read-drop`: a value read inside the guard of `Box::try_clone`
  and dropped.

The unit test covers a guarded write (exempt), an unguarded write, a write
through the shared pointer, a witness of another type, and a read in the
`None` arm (all violations). All 13 (W) controls were detected.

**The eight rows.** `scripts/auto_trait_basis.py` lists them in `ROWS`,
pinned by file and impl text (whitespace removed) and checked present at
their lines: `vec.rs:93`, `94`, `deque.rs:36`, `40`, `boxed.rs:229`, `232`,
`boxed/slice.rs:275`, `277`. A row takes the disposition `auto-trait-shadow`
(added to `premise_status.DISPOSITIONS` and `NAMED_BASES`, hook
`auto_trait_basis`, called after `handle_basis`) only while all of the
following hold:

- (E) domain `owned` passes, every row's bounds are among its negatives, and
  its controls are detected (`auto-trait-shadow:E:owned`);
- (W) passes for the row's type on the host MIR, and no other target that
  ran failed for it;
- every (W) control is detected (`auto-trait-shadow:W:controls`);
- the charge closure is checked (`charge-closure:checked`) and lists the type;
- for `Vec` and `VecDeque`, the certificate's owner closure report has the
  owner closed.

The basis is selected by site, like `handle_closure.basis`, so the rows'
contracts were not rebound. `source_certificate.py` runs
`auto_trait_basis.run`, adds its tokens, records the report under
`auto_trait`, and prints every row with each of the four targets (pass, FAIL
or unverified), its exempted sites and the stated limits.

Standalone run of `python3 scripts/auto_trait_basis.py`:

| Row | (E) | x86_64 Linux | aarch64 Linux | x86_64 Windows MSVC | aarch64 Apple | Exempted sites |
| --- | --- | --- | --- | --- | --- | --- |
| `vec.rs:93`, `94` | pass | pass | pass | pass | pass | none |
| `deque.rs:36`, `40` | pass | pass | pass | pass | pass | none |
| `boxed.rs:229`, `232` | pass | pass | pass | pass | pass | `Box::try_clone` (`boxed.rs:118` impl), guard `bb3` |
| `boxed/slice.rs:275`, `277` | pass | pass | pass | pass | pass | none |

Rows moved: none yet in a certificate run. The eight rows move from
`premise-stated-not-proved` to `auto-trait-shadow` when
`source_certificate.py` runs with the closures checked. That run was not done
here; the coordinator verifies it on merge.

#### Auto-trait rows: the coordinator's review of `a324865` (2026-12-09)

The coordinator's review of `scripts/shared_writes_mir.py` (by reading, not
by running) named two gaps in condition 2. Three controls were added for them
before any certificate run. Run on the code as it was, two were missed and one
was detected only as an unresolved call, not through condition 2:

| Control | Defect | Before the fix | After the fix |
| --- | --- | --- | --- |
| `vec-maybeuninit-assume-init` | read as `MaybeUninit<T>`, `assume_init()`, dropped | detected only as unresolved `assume_init` | detected (consumes a read-out value) |
| `vec-manuallydrop-into-inner` | read as `ManuallyDrop<T>`, `into_inner()`, dropped | missed | detected |
| `vec-copy-name-collision` | a non-`Copy` `vec::Cursor` (with `Drop`) named like the `Copy` `btree_map::iter::Cursor`, read and dropped | missed | detected |

Fixes, with nothing else weakened:

1. A value is also read out when a `move` or `copy` of a read-out value, or a
   call given a read-out value by value, produces it. This covers
   `assume_init`, `into_inner`, casts, fields and aggregates. It applies only
   when the source operand carries ownership bits (`latent`): a type that may
   own a resource, or a `MaybeUninit`, `ManuallyDrop`, `Option`, tuple or
   array of one. Propagation from every value was tried first and flagged
   results of calls on references and `Copy` values (for example the `Result`
   of `try_clone_into_in` called with a read-out `&T`), so it was narrowed to
   ownership-carrying sources.
2. The type of a consumed operand is the outermost projection's type
   (`((_4.1: ManuallyDrop<T>).0: T)` is a `T`).
3. `Copy` types are matched by full MIR path, formed from the file's module
   path (`src/a/b.rs` and `src/a/b/mod.rs` give `a::b`). The hand list of bare
   names is removed. A type in an inline module is not listed, so it counts as
   owning.

Checks after the review fixes (product source unchanged since `b6760af`):

| Check | Result |
| --- | --- |
| `python3 scripts/auto_trait_basis.py` | exit 0; (E) pass (20 negatives, 3/3 controls); (W) all four targets ran, `Vec`, `VecDeque`, `Box`, boxed slice `IntoIter` pass on each, one exempt site (`Box::try_clone`) per target; 16/16 (W) controls detected |
| `python3 -m unittest test_verify` (1.95.0) | 118 OK (one expected-count dict gained the `auto-trait-shadow` key) |
| `RUSTUP_TOOLCHAIN=1.95.0 bash scripts/verify.sh` (quick) | PASS |

Not run: `scripts/source_certificate.py` (the run that moves the eight rows),
Kani, Verus, Miri, the link profiles.

#### Coordinator verification of the auto-trait-shadow merge (claude/i16-hash `80f75b7`, merged as `3a26556`)

All runs were done one at a time on the merged tree, with Rust 1.95.0 and the
MIR of nightly-2026-08-21.

| Check | Result |
| --- | --- |
| `scripts/auto_trait_basis.py`, first run | exit 0. The three cross targets printed as **unverified** (no MIR), because their `core` was not installed for the nightly here. The checker reported this correctly and did not count those targets as passing |
| `rustup target add` for the nightly (aarch64-linux, windows-msvc, aarch64-apple), then `auto_trait_basis.py` again | exit 0. (W) passes on all **4** targets for all 8 pinned impl rows. One exempt site is printed, `Box::try_clone` (copy witness, guard `bb3`), and no other |
| `scripts/shared_writes_mir.py --controls` | exit 0, **16 of 16** controls detected. These include the three controls of the coordinator review: `vec-maybeuninit-assume-init`, `vec-manuallydrop-into-inner` and `vec-copy-name-collision`. Each is detected through condition 2 |
| `scripts/test_verify.py` | 118 tests OK |
| machine-code identity (`bytecheck.sh` against `72c1872`) | same in every profile, 0 different |
| recount with the auto-trait tokens (the certificate's inputs, run outside `source_certificate.py`) | `auto-trait-shadow`: **2**; `premise-stated-not-proved`: 587 → **585** |

**Why 2 rows and not 8.** `auto_trait_basis.ROWS` pins 8 `unsafe impl` sites.
In the premise-row inventory of the certificate (1,197 rows), only the two
`VecDeque` impls (`src/deque.rs:36`, `40`) are premise rows. The six impls of
`Vec` (`src/vec.rs:93`, `94`), `Box` (`src/boxed.rs:229`, `232`) and the boxed
slice `IntoIter` (`src/boxed/slice.rs:275`, `277`) are not in the inventory
under any disposition, so the basis moves no count for them. The unit's
report ("wire the 8 rows") referred to the 8 pinned impl sites, not to 8
premise rows.

Not run on the merged tree: the full `source_certificate.py`, Kani, Verus,
Miri and Loom. The hash rows of `hash_auto_trait_owner` (12) stay stated:
they have no (O).

### The typed-transfer and Rc macro rows (owner decision of 2026-12-09, item 2)

Record: "Owner decisions of 2026-12-09", item 2, on `claude/busy-turing-9o50cg`
(`10142d6`). The rows may take `pinned-handle-induction+trust` when each row's
credit transfer across the type change is covered by a listed harness or pin
of the composition. The decision names `downcast`, the two `assume_init`,
`try_into_array`, `try_default`, `rc_unsize`, `rc_weak_unsize` and
`pin_rc_unsize` twice: 9 rows. (My report before the decision called them 8;
that was a miscount.) No product file changed.

**Coverage, per row** (`handle_closure.TRANSFER`, checked by
`check_transfers`): the cast the row performs is a question-B pin
(`TRANSFER_PINS` into `FROM_RAW`), and every harness listed with the row
contains the call of the row's function (`TRANSFER_RUNS`).

| Row function | Question-B pin of its cast | Handle harness (payload through the new handle) | Credit harness (the words across the transfer) |
| --- | --- | --- | --- |
| `try_into_array` | `try_into_array` | `handle_slice_casts_keep_the_payload_place` | `credit_converting_constructors_start_with_one_strong_credit` |
| `try_default` (`Strong<[T], C>`) | the slice `assume_init` | `handle_assume_init_keeps_the_payload_place` | none: the handle harness asserts `strong_count == 1` and `weak_count == 0` of the result |
| `downcast` | `downcast` | `handle_unsizing_and_raw_casts_keep_the_payload_place` | `credit_unsizing_and_downcast_keep_the_credit` |
| `rc_unsize` | `rc_unsize` | the same | the same |
| `rc_weak_unsize` | `rc_weak_unsize` | the same | the same |
| `pin_rc_unsize` (2 rows) | `pin_rc_unsize` (its cast is `rc_unsize`'s) | the same | the same |
| `assume_init` (`Strong<MaybeUninit<T>>`) | `assume_init` | `handle_assume_init_keeps_the_payload_place` | `credit_sized_constructors_start_with_one_strong_credit` |
| `assume_init` (`Strong<[MaybeUninit<T>]>`) | the slice `assume_init` | the same | `credit_slice_constructors_start_with_one_strong_credit` |

`try_default` was run by no harness before this step. One call was added to
`handle_assume_init_keeps_the_payload_place` (`cfg(kani)` only):
`<Rc<[u64]> as TryDefault>::try_default()`, with its length and its two counts
asserted. No credit harness runs it; its credit words are the two count
assertions in the handle harness, and its cast is the pinned slice
`assume_init` cast. Every row is covered; no row of the list stays stated.

The Arc macro rows (`arc_unsize`, `arc_weak_unsize`, `pin_arc_unsize` twice)
are not in the decision and stay stated; the unit test checks that no Arc
macro row has the basis.

**Rows moved** (9; every old disposition premise-stated-not-proved):

| Contract | Site | Function | New disposition | Instantiation |
| --- | --- | --- | --- | --- |
| `shared_payload_extent` | `src/shared/convert.rs:114` | `try_into_array` | `pinned-handle-induction+trust` | [u64] of length 1 and 2, N = 2; Rc, Unmetered |
| `shared_payload_extent` | `src/shared/convert.rs:242` | `try_default` | `pinned-handle-induction+trust` | [u64] of length 0; Rc, Unmetered |
| `shared_typed_transfer` | `src/shared/traits.rs:93` | `downcast` | `pinned-handle-induction+trust` | u64 as dyn Any; Rc, Unmetered |
| `shared_header_caller` | `src/shared/unsize.rs:9` | `rc_unsize` | `pinned-handle-induction+trust` | u64 as dyn Any; Rc, Unmetered |
| `shared_typed_transfer` | `src/shared/unsize.rs:36` | `rc_weak_unsize` | `pinned-handle-induction+trust` | u64 as dyn Any; Rc, Unmetered |
| `shared_payload_extent` | `src/shared/unsize.rs:60` | `pin_rc_unsize` | `pinned-handle-induction+trust` | u64 as dyn Any, pinned; Rc, Unmetered |
| `shared_payload_extent` | `src/shared/unsize.rs:61` | `pin_rc_unsize` | `pinned-handle-induction+trust` | u64 as dyn Any, pinned; Rc, Unmetered |
| `shared_typed_transfer` | `src/shared/value.rs:160` | `assume_init` | `pinned-handle-induction+trust` | u64; Rc, Unmetered |
| `shared_typed_transfer` | `src/shared/value.rs:318` | `assume_init` | `pinned-handle-induction+trust` | [u64] of length 0 and 2; Rc, Unmetered |

**Controls added** (`handle_closure.py --controls`, 14 now): a transfer row
whose harness does not run its function (`try_default` given the `get_mut`
harness) and a transfer row whose cast has no question-B pin are refused. The
12 Kani product-defect controls of the composition already include one per
cast these rows perform.

**Checks** (this tree, one at a time; a first full run was lost to a
container restart and was rerun from the start):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/handle_closure.py --controls --kani --kani-controls` | 21 rows; 7 of 7 harnesses, 9 covers; 14 controls refused; 12 Kani controls detected | 2 min 13 s |
| `python3 scripts/verify_shared.py --kani --mutations` | PASS, exit 0: 187 bindings; Kani 52 of 52, 2 of 2 budget, 6 of 6 reduced-count; credit 15, allocation 10 and 1, handle 7 again by exact name; Kani controls 8, 9 and 12 detected; 34 Verus and compiled controls detected | 21 min 21 s |
| `python3 scripts/test_verify.py` | 114 tests OK | 6 min |
| `bash scripts/verify.sh` (quick) | PASS | 6 min 24 s |
| `python3 scripts/check_unsafe_inventory.py` | OK, 608 blocks | |
| machine code, 8 executables, `336ef86` against this tree | 691/834/706/645/573/844/723/705 function bodies, 0 different; this tree rebuilt in the base directory byte-identical for all eight | |

Not run: `scripts/source_certificate.py`, Loom, Miri, `owner_closure.py
--controls`, `verify_deque.py`.

**Unit counts now** (shared bindings under `src/shared.rs` and
`src/shared/`): solver-and-source-connected 21, `trust-boundary` 10,
`pinned-credit-induction+trust` 26, `instantiated-kani` 1,
`instantiated-kani+local` 31, `pinned-handle-induction+trust` 21,
premise-stated-not-proved 24; total 134. 103 rows moved against `336ef86`
(97 under `src/shared*`, 6 under `src/budget*`).

**Rows left stated (24):** the 14 `AtomicCount` bodies (owner decision on
question 3); the 7 `shared_source_retirement` rows (no approved rule for the
layout size at retirement); the 4 Arc macro rows. (14 + 7 + 4 = 25 includes
`AtomicCount::retire`, which is both an `AtomicCount` body and a retirement
row: 24 rows.)

#### Coordinator verification of the typed-transfer merge (claude/i16-shared `f897d62`, merged as `c4c9daf`)

**Correction of the decision record.** Item 2 of "Owner decisions of
2026-12-09" says "the 8 typed-transfer and Rc macro rows". Its own list names
9 sites: `downcast`, `assume_init` twice, `try_into_array`, `try_default`,
`rc_unsize`, `rc_weak_unsize`, and `pin_rc_unsize` twice. The decision covers
these 9.

**`try_default`.** Before this step, no harness ran this function. The unit
added one call to the handle harness `handle_assume_init_keeps_the_payload_place`.
That harness is `cfg(kani)` only, and the call asserts `len 0`,
`strong_count 1` and `weak_count 0`. No credit-closure harness runs it. The
row's cast is covered by the question-B pin of the slice `assume_init`. The
decision's condition is "a listed harness or pin", and that holds. The row is
recorded as covered by the handle harness and the pin, not by a credit
harness.

Runs on the merged tree, one at a time:

| Check | Result |
| --- | --- |
| `scripts/handle_closure.py --controls --kani --kani-controls` | exit 0: 21 rows, 7 of 7 harnesses (9 covers), 14 of 14 text controls refused, 12 of 12 Kani controls detected. Its standalone `status` prints `blocked`, because it lists the tokens of the other closures that only the certificate run supplies; this is not a failure |
| `scripts/verify_shared.py --kani --mutations` | exit 0: 187 bindings, `Kani=True`, controls detected |
| `scripts/test_verify.py` | 118 tests OK |
| machine-code identity (`bytecheck.sh` against `72c1872`) | same in every profile, 0 different |
| recount | `pinned-handle-induction+trust`: 12 → **21**; `premise-stated-not-proved`: 585 → **576** |

Not run on the merged tree: the full `source_certificate.py`, Loom and Miri.

#### Hash table: the local-plus-model trial (owner decision `dc06a68`), result (2026-12-09)

A trial only. No row moves and no basis name is granted. The only product
file touched is `src/collections/hash_map/proofs.rs`, which is `#[cfg(kani)]`
(`mod proofs;` in `hash_map.rs`) and is not built into the product. Runner:
`scripts/hash_slot_trial.py`. It runs one job at a time under an 11 GiB
address-space cap, records elapsed time and peak child RSS, and puts logs in
`target/verification/hash-trial/`.

**Part (1): single-slot writers, actual-Rust Kani 0.68.0 / CBMC 6.11.0.**
Module `collections::hash_map::proofs::slot_trial`, `(K, V) = (u8, u8)`,
`buckets = 2^k`. Each harness checks four things:

- the written byte and its mirror;
- every other control byte `j` (a free index) is unchanged;
- `Δlen = full(new) − full(old)` and `Δgrowth = empty(new) − empty(old)` (the
  tombstone count is not a field; its change is that of the `DELETED` class of
  the same byte);
- for `insert_at` and `erase`, the slot's pair.

| Harness | Table | Result | Time (incl. build) | Peak RSS | Covers |
| --- | --- | --- | --- | --- | --- |
| `trial_set_control_writes_the_byte_and_its_mirror_only` | `RawTable::allocate`, free `k` | pass | 14.0 s | 552 MiB | 4/4: k ≥ 40, k < 4, mirrored byte, unmirrored byte |
| `trial_insert_at_counts_follow_the_slot_class` | `RawTable::allocate`, free `k`; old byte `EMPTY` or `DELETED` set by `set_control` | pass | 20.8 s | 581 MiB | 4/4: k ≥ 40, k < 4, tombstone reused, empty slot used |
| `trial_erase_counts_follow_the_slot_class` | the `checked_layout` allocation without the `EMPTY` fill, so every control byte starts arbitrary; old byte full, set by `set_control` | pass | 45.1 s | 640 MiB | 4/4: k ≥ 40, k < 4, tombstone left, empty slot left |

Assumptions of the harnesses (caller facts, not proved here): `index <
buckets`; for `insert_at` the slot is vacant, and `growth > 0` when it is
`EMPTY`; for `erase` the slot is full with an initialized pair, `len > 0` and
`growth < usize::MAX`.

Controls: deliberate product defects in a scratch copy of `raw.rs`. A control
counts as detected only when Kani names a failed check; an out-of-memory
result is not a detection.

| Control | Defect | Harness | Result |
| --- | --- | --- | --- |
| `set-control-no-mirror` | the mirror byte is not written | `set_control` | detected |
| `set-control-extra-byte` | one more byte written at `buckets` | `set_control` | detected |
| `insert-at-growth-on-tombstone` | growth decremented on a reused tombstone too | `insert_at` | detected (also trips the checked subtraction of `wrapping_sub` when growth is 0) |
| `erase-growth-on-tombstone` | growth incremented when a tombstone is left | `erase` | detected |
| `erase-len-kept` | `len` not decremented | `erase` | detected |

What was infeasible, or is not covered:

- **`mask` as a full free word.** CBMC encodes a pointer as object bits plus
  offset bits (16 + 48 by default), so a table of `2^47` or more buckets is
  past `2^48` bytes and the offset checks fail. That is a limit of the
  encoding, not of the product: with the default encoding k ≤ 46 passes and
  k = 47 fails; with `--object-bits 8`, k ≤ 53 passes and the full word still
  fails. The harnesses use `k ≤ 46` (`TRIAL_K_LIMIT`); tables of `2^47` or
  more buckets are not covered by part (1).
- **First `erase` attempt.** It ran on an `allocate`d table with 32 havoc
  stores and reached 13.6 GB RSS. CBMC ran out of memory, the kernel killed
  processes, and the session's worker restarted. Rebuilt as above
  (arbitrary bytes from the allocation, no havoc stores), it runs in 640 MiB.
  Kani prints `VERIFICATION:- FAILED` for an out-of-memory run too; the
  runner now classifies that as `oom`.
- **Iterator per-slot steps.** In `IntoIter::next`/`fold` and
  `Drain::next`/`fold`, retiring a slot (`set_control(index, EMPTY)` and
  `len - 1`, when `(K, V)` needs drop) is inline, and the iterators' `table`
  field is private to `iter.rs`. From `proofs.rs` only the bytes (through a
  saved `ctrl`) and `Scan::remaining` are observable, not `table.len`. A
  harness that checks `Δtable.len` needs a `#[cfg(kani)]` child module inside
  `iter.rs` (a product file, with a machine-code identity check). Not done in
  this trial. `Scan::fill_group` also loops over groups, so with a free mask
  the visited slot would have to sit in group 0. `Iter` and `IterMut` steps
  write no control byte.

**Part (2), draft scope of the Verus model (not built).** The model state is
the control array `c: Seq<u8>` of length `buckets + 16`, with `buckets = 2^k`
for every `k`. Its invariant:

- `c[buckets + i] == c[i % buckets]` for `i < 16`;
- `len == #{i < buckets | full(c[i])}`;
- `growth == capacity_for(mask) − len − #{i < buckets | c[i] == DELETED}`.

Part (1)'s writers are the model's one-slot update; that step is what the
trial checked in Rust. Loops to model, each with its postcondition:

| Product loop | Model obligation |
| --- | --- |
| `RawTable::find` (`raw.rs` 233/238), `find_insert` (270/276), `vacant` (320) | the triangular probe over `groups` visits every group once (`probe_next` stride); returns a full slot with the tag, or a vacant slot, or none; terminates within `groups` steps |
| `RawTable::rehash` (397, 414, 420) | phase 1 marks every full byte pending and every other byte `EMPTY`; phase 2 reinserts each pending slot exactly once; at the end `len` is unchanged, there are no tombstones and `growth = capacity_for(mask) − len` |
| `Clear::run` (468, 477, 487) and the owner drops through it (`Owner::drop`, `Drain::drop`) | every full slot dropped exactly once (also when a drop unwinds: `pending`/`index` frontier); then all bytes `EMPTY`, `len = 0`, `growth = capacity_for(mask)` |
| `Scan::fill_group` / `fold_indices` (`iter.rs` 27, 57, 63) | visits each full slot of the snapshot exactly once in increasing order; `remaining` counts the unvisited full slots |
| `ExtractIf::try_next` (`iter.rs` 457), `HashMap::try_retain` (`hash_map.rs` 147) | the scan composed with part (1)'s `erase` step |
| `HashMap::resize` (`hash_map.rs` 334) | every full source slot moved once into the new table by `insert_at` (part (1)); source scanned once |
| `HashMap::try_clone` (`hash_map.rs` 520), `try_clone_in` (560), `RawTable::try_clone_copy` | the copy has the same full set and tags; counts equal |

**Part (3), product bodies to pin for the reviewed projection (draft list).**
`src/collections/hash_map/raw.rs`:

- `RawTable::find`, `find_insert`, `vacant`, `rehash`, `clear`,
  `try_clone_copy`, `allocate`;
- `Clear::run` and `Drop for Clear`, `Owner`, `Storage`, `Free`;
- the part (1) writers `set_control`, `insert_at`, `erase`.

`src/collections/hash_map/geometry.rs`: `mirror`, `probe_next`,
`checked_sizes`.

`src/collections/hash_map/iter.rs`:

- `Scan::new`, `fill_group`, `take_cached`, `next`, `fold_indices`;
- `next`/`fold` of `IntoIter` and `Drain`, `Drop for Drain` and `Restore`,
  `ExtractIf::try_next`.

`src/collections/hash_map.rs`: `try_retain`, `resize`, `try_clone`,
`try_clone_in`, `Drop for HashMap`.

Under decision 1 of the fourth set of 2026-11-30, a reviewed projection is
not a proof, and its rows block completion unless the owner decides
otherwise. Question 6 (`cfg(kani)` loop contracts on these product loops)
remains the alternative for part (2) that needs no projection.

#### Hash table: the storage pairing I3 (owner decision `73b0d3d`), model text, lemma and controls (2026-12-09)

`tools/memory-proof/hash-map.verus.rs`, after `hash_table`:

- `paired_table(t, mask, live, start, bytes, offset)`. For a live table it
  says:
  - the pair layout facts: `is_pow2(align)`, `align > 0`, `size % align == 0`;
  - `table_allocation(start, bytes, align)`: `start > 0`,
    `start % table_align(align) == 0` (`table_align` is `max(align, 16)`),
    `start + bytes <= usize::MAX`;
  - `ctrl == start + offset`;
  - the controls are `mask + 17` bytes of size and alignment 1;
  - the slots are `mask + 1` elements ending at `ctrl`.

  Otherwise (empty) `ctrl` is address 1, the dangling `NonNull<u8>`. The
  allocator item and the pair-layout facts are trusted, as in
  `paired_storage`. The predicate is specific to this pairing.
- `paired_table_valid` (the lemma) derives `hash_table(t, mask)` (`raw_valid`
  of the slot array and of the `mask + 17` control bytes) from
  `paired_table(t, mask, true, ...)` and the layout facts that `checked_sizes`
  ensures (`offset >= size * buckets`, `bytes == offset + buckets + 16`,
  `bytes <= isize::MAX`, `offset % table_align == 0`), as `paired_raw`
  derives `raw_valid`. The zero-sized pair is a real allocation (`size = 0`,
  slots at `ctrl`). Helper lemmas:
  - `small_pow2_divides_16`: a power of two below 16 divides 16;
  - `one_is_pow2`;
  - `multiple_of_multiple`.
- `hash_paired_table_caller` calls the product `geometry::checked_sizes`. It
  turns its `offset & (align - 1) == 0` into `offset % align == 0` by bit
  vector, and proves that every live table paired with the result is a
  `hash_table`.

Result: the composed model (storage kernel + model + product crate, Verus
0.2026.11.02, `RUSTUP_TOOLCHAIN=1.95.0`) gives 490 verified, 0 errors.

Controls (`scripts/verify_hash_map.py`, `SOLVER_CONTROLS`, run by
`--mutations`), each detected with one error inside `paired_table_valid`:

| Control | Change | Refusal |
| --- | --- | --- |
| `paired_table_offset_changed` | `ctrl == start + offset + 16` | `hash_table` not established |
| `paired_table_layout_changed` | `table_allocation(start, offset, ...)` (the allocation without the control span) | `hash_table` not established |
| `paired_table_dangling_live` | a live table may have `ctrl == 1` | a lemma precondition fails |

Not done, as the decision requires: establishing the pairing at every writer
of `ctrl` (the three literals, the whole-table moves and swaps). No row moves
on the pairing alone, and no row is bound to it.

Checks for the trial and the pairing (`src` change since `24cfbb4`: only the
`#[cfg(kani)]` module `src/collections/hash_map/proofs.rs`):

| Check | Result |
| --- | --- |
| `python3 scripts/hash_slot_trial.py`, each harness alone, then `--controls` | 3/3 pass, 5/5 controls detected (tables above) |
| composed hash model with the pairing (storage kernel + model + product crate) | 490 verified, 0 errors; 3/3 pairing controls detected |
| `python3 -m unittest test_verify` (1.95.0) | 118 OK |
| `RUSTUP_TOOLCHAIN=1.95.0 bash scripts/verify.sh` (quick) | PASS (an earlier run failed `format` on the new harness lines; fixed with `rustfmt`) |

Not run: the full `verify_hash_map.py --mutations` (all of its controls),
`source_certificate.py`, Miri, the link profiles. The trial's Kani harnesses
are not in `verify_hash_map.HARNESSES`. That script's existing Kani run uses
`--object-bits 12`; under it the trial's size limit would move to about
`k <= 50`, which was not run.

#### Correction of the record: the machine-code identity condition of the `edges` contract (2026-12-09)

Item 1 of "Owner decisions of 2026-12-09" needs two corrections.

- **The path.** The text says `src/collections/btree/node.rs`. The file is
  `src/collections/btree_map/node.rs`.
- **The check.** The text says "`bytecheck.sh` against `72c1872`". That script
  is the coordinator's local wrapper of the rule F check and is not in the
  repository. Commit `72c1872` is on origin. The wrapper builds only five
  executables (`deque`, `jzap-throughput-analysis`, `string`, `binary_heap`,
  `scratch_slice`). None of them contains B-tree code, so the wrapper alone
  could not show that a `node.rs` change leaves the machine code unchanged.

The condition is the rule F identity check: `tools/perf-audit/codegen_diff.py`
with v0 mangling on release builds, base against new. For a change to a
B-tree file, the check must include the `btree` and `btree_set` executables.

The B-tree unit ran exactly this check on `ec449a0` against `35bb20d`, the
head just before the contract:

- All seven executables (the five above plus `btree` and `btree_set`) are
  byte-identical, and so is a rebuild of the base against itself.
- `codegen_diff` reports 691/834/706/645/573/749/833 functions the same and
  0 different.
- A control, `#[inline(never)]` on `edges` outside `cfg(kani)`, is reported
  (37 different in `btree`, 79 in `btree_set`).

The check meets the condition as corrected. Earlier coordinator byte checks
used only the five-executable wrapper. They covered changes outside the
B-tree code only, and that is what they are cited for.

#### Coordinator verification of the hash trial merge (claude/i16-hash `691564a`, merged as `4e7942c`)

Runs on the merged tree, one at a time. A container restart interrupted the
first attempt; its partial logs were discarded, and the runs below were
started again from the beginning.

| Check | Result |
| --- | --- |
| `scripts/hash_slot_trial.py --controls` | pass. The three trial harnesses verify: `set_control` in 22 s, `insert_at` in 12 s, `erase` in 31 s; peak RSS at most 641 MiB. Every reachability cover is satisfied, including tables of at least 2^40 buckets and tables smaller than one group. 5 of 5 product-defect controls are detected with a failed check |
| `scripts/verify_hash_map.py --kani --mutations` | **fail (exit 1)**. Kani verified all 10 harnesses, with 0 failures. The script asserts "7 successfully verified harnesses", and its harness filter now also matches the 3 trial harnesses. The run stopped there, before its mutation controls. The unit has been asked to fix the expected set without weakening the check and to rerun |
| `scripts/verify_hash_map.py --mutations` (without `--kani`) | pass, `complete=False` because Kani was not part of this run. Verus composition and 59 controls detected, among them `paired_table_offset_changed`, `paired_table_layout_changed` and `paired_table_dangling_live` |
| `scripts/test_verify.py` | 118 tests OK |
| machine-code identity (five-executable wrapper; the change is a `cfg(kani)` module only) | same in every profile, 0 different |

The trial moves no row. Not run on the merged tree: `source_certificate.py`,
Miri, the link profiles, and the Kani mutation controls of
`verify_hash_map.py` (pending the fix above).

Correction after the coordinator's merge (`4e7942c`): `verify_hash_map.py
--kani` selected harnesses by the prefix `collections::hash_map::proofs::`,
so it also ran the three `slot_trial` harnesses. It reported 10 verified
while it asserts 7, and exited 1. It now runs exactly the seven harnesses of
`HARNESSES` with `--exact`; the count assertion is unchanged. The trial
harnesses run only through `hash_slot_trial.py`.

`JZAP_VERUS=... RUSTUP_TOOLCHAIN=1.95.0 python3 scripts/verify_hash_map.py
--kani --mutations`: exit 0 in 1175 s, `complete=True`. Kani ran 7/7
harnesses with 0 failures. The summary lists 61 controls, each asserted
detected by the script; they include the three pairing controls.

#### Coordinator verification of the hash harness-list fix (claude/i16-hash `3c8b66d`, merged as `fc0b5e3`)

The fix passes the seven names of `HARNESSES` to Kani with `--exact`. The
assertion "Complete - 7 successfully verified harnesses, 0 failures, 7 total."
is unchanged, so a missing or extra harness still fails. The coordinator read
the diff: it changes only the harness selection, and no check is removed.

`scripts/verify_hash_map.py --kani --mutations` on the merged tree: exit 0,
`complete=True`, status `pass`, 61 controls detected (the three
`paired_table` controls among them). This completes the verification left
open in the previous subsection. The trial moves no row.


## Unit 3: B-tree

Issue #16, session of 2026-12-08, branch `claude/i16-btree` (start
`336ef86`). Status: **stopped at the design.** The premises of the B-tree
rows are facts about a heap graph (node headers behind raw pointers and the
shape of the tree), and the approved bases do not reach them. No contract
moved, no harness was written, and no file other than this document changed.
Kani and Verus were not run for this unit. (That was the state at the stop;
the work after the owner's direction of 2026-12-08 is the last subsection.)

### Rows

From `scripts/btree_bindings.check()` on this tree (the scanner inventory of
`unsafe_sites` over the eight map files) and `premise_status.premise`: 225
rows, 54 contracts. Four rows are `no-premise` already (`btree_initial_state`:
`allocate`, `Spares::reserve`, `Spares::recycle`). The other 221 rows, in 53
contracts, are `premise-stated-not-proved`. The three set files have no
unsafe or metadata site (`verify_btree_set.bindings` asserts it), so every
row is under `src/collections/btree_map*`. The B+ ancestor read and the
bounded `kani:` scenarios are unit 10 and are not counted here.

The `requires` of the 53 contracts (`tools/direct-verus/btree-adapters.rs`,
`tools/memory-proof/btree.verus.rs`), grouped by the fact they need:

| Group | Premise, in the words of the maintained functions | Contracts | Rows |
| --- | --- | ---: | ---: |
| G1 node count | `count<=11` of a node read through `node::len`; span arguments inside 11 pairs or 12 edges (`i<11`, `i<12`, `from+count<=11`, `n<=11`, `to<=11`) | 20 | 66 |
| G2 kernel occupancy | the occupancies a node kernel is called with: `old<11,i<=old` (insert), `old==11` (split), `0<old<=11,i<old` (remove), `left_old+right_old+1<=11`, `0<parent_old<=11,i<parent_old` (merge, steals), `index<=left_old` (suffix) | 7 | 14 |
| G3 cursor and parent index | `index<count` (pair cursor), `index<=count` (leaf edge), `parent_index<=parent_count`, `index<=11` of a packed position | 9 | 68 |
| G4 heights and shape | `height<usize::BITS`, `level<height` for a node that has a parent, `counts@.len()>height` (a path of `height` edges below the root exists), `children>0 ==> height>0`, `0<count` on a border path, `left==11` in packed construction, `count<5` with `left<=11,right<=11` at a rebalance | 13 | 54 |
| G5 lengths and credit | `remaining>0`, `length<usize::MAX`, a recounted subtree `<=limit`, `allocated+1<=reserved+retired` | 4 | 19 |
| G6 function-local guard only | `height>0` (`shrink_root`, from its own `while`), `remaining>0` (`State::take`, from its own early return); counted in G4 and G5 | (2) | (7) |
| Marker impls | 14 `unsafe impl Send`/`Sync` rows bound to `btree_cursor_state` and 2 bound to `btree_layout_slot`; the contract's numeric premise does not describe the site | (2) | (16) |

A contract is listed under the first group its `requires` needs; most G3 and
G4 contracts also carry `count<=11`. The group sums (66, 14, 68, 54, 19; 221 in all) are a
reading aid; the dispositions below do not depend on the split.

### The tree invariant

Every premise above is a consequence of one invariant of a live map, written
here in the words the maintained callers use
(`docs/direct-source-migration.md`, "B-tree callers through product kernels",
lists the same nine premises as stated):

1. *Node header.* Every live node has `count<=11`. A node with a parent has
   `parent_index<=parent_count`, and the parent's edge `parent_index` is that
   node.
2. *Shape.* The root has no parent. A node at `level>0` has `count+1`
   initialized live children at `level-1`; a node at level 0 is a leaf
   allocation. Every leaf is `height` edges below the root, and
   `height<usize::BITS`.
3. *Balance.* A non-root node has `count>=5` between operations; an internal
   node has `count>0`.
4. *Length.* `len` is the number of initialized pairs of the tree.
5. *Dependent states.* A pair cursor has `index<count` of its node and its
   packed height is the node's level; a vacant cursor is a leaf edge
   `index<=count`. `State`, `BorrowState`, `OccupiedEntry`, `VacantEntry`,
   `IntoIter` and `ExtractIf` hold such cursors of one live interval with
   `remaining` pairs. An `InsertPlan` holds one spare per full node of the
   path and its `stop` is the first node that is not full. A `Spares` list
   threads empty nodes through `parent` and tags the kind in `parent_idx`. A
   `Pool` holds at least one node per node the packed output still needs.

Items 1 to 4 quantify over every node of a tree of unbounded size (up to
`usize::BITS - 1` levels of up to twelve children). Item 2 is recursive: a
node header does not store its own level or kind, so "this node is internal"
is not a fact of one node; it is fixed by the distance from the root.

### Constructors and writers of the invariant words

Scanner inventory (`state_sites` over the map files, `cfg(kani)` proof
modules excluded; the pointer writes that the assignment channel does not
see were read from the source and are marked).

| Word | Where it lives | Writers |
| --- | --- | --- |
| `Leaf::len` (`Count`, private tuple field of `node.rs`) | node header, behind `NonNull<Leaf<K, V>>` | two constructions of `Count`: `allocate` (`addr_of_mut!(..).write(Count(0))`, a pointer write) and `set_len` (`(*node.as_ptr()).len = Count(n as u16)`). `set_len` is called on 13 lines of `node.rs` (`insert`, `split`, `move_suffix`, `remove_leaf`, `merge`, `steal_left`, `steal_right`, `Spares::recycle`) and once in `operations.rs` (`clone_node`) |
| `Leaf::parent`, `Leaf::parent_idx` | node header | assignments: `set_child` (both), `Spares::reserve`, `Spares::take`, `Spares::recycle` (both, as list link and kind tag), `BTreeMap::shrink_root` (`parent = None`); pointer writes in `allocate`. `set_child` has 7 call lines (`fix`, `steal_right`, `commit_insert`, `try_split_off`, `clone_node`, `pillar_from_pool`, `bulk_push`); `fix` has 7 call lines in `node.rs` |
| `Branch::edges` | node body | pointer writes only: `edge(..).write` in `set_child`, `insert`, `steal_left`; `ptr::copy` in `edges` |
| `BTreeMap::root`, `height`, `len` | owner struct | 14, 11 and 17 assignments (`clear`, `commit_fit`, `commit_insert`, `remove_at`, `shrink_root`, `bulk_push`, `pillar_from_pool`, `try_append`, `try_split_off`, the three clones, `into_iter`) and the struct literal of `new_in` |
| `Cursor::position` | value type, copied freely | `Cursor::new` (23 call lines outside `node.rs`) and `set_index`; `BorrowEdge` likewise |
| `State`/`BorrowState` `front`, `back`, `remaining` | iterator structs | 7, 6 and 6 assignments, and the struct literals of `new`, `empty`, `clone`, `remaining`, `range_state` |
| `Spares::head`, `NodeGuard::pairs`/`children`, `InsertPlan` fields | guard structs | 4 assignments of `head`, 2 + 2 of `pairs`/`children`, and their struct literals |

Two things follow. The header words are not fields of an owner struct: all
four node words are also written through `addr_of_mut!`, `ptr::write`
and `ptr::copy`, which the scanner's assignment, borrow and pattern channels
do not list, so a pinned writer set would need a new channel. And no writer
is total: `set_len(node, n)` stores whatever `n` it is given; the value is
at most 11 only because of the occupancy the caller read from other nodes
(G2), which is the invariant again.

### Why no approved basis closes it

| Basis | Finding |
| --- | --- |
| `state-invariant`, `direct-source`, `verified-caller` | Every B-tree product type holds a `NonNull` (`Link<K, V>`), which this Verus does not accept (`docs/direct-source-migration.md`; unit 1, "Approach under the constraint"). The maintained callers are verified over integers with the tree premises as their `requires`; the callers of those callers are the product functions themselves |
| `instantiated-kani` | The basis needs harnesses that start from an arbitrary owner under the invariant (a pinned fixture helper, no other assumption) and an inductive closure over a pinned writer set. An arbitrary owner here is an arbitrary tree: Kani has no nondeterministic heap, so a fixture must allocate a concrete number of nodes, which fixes a maximum height and node count. That is a bounded scenario of the kind unit 10 is to replace, not "every machine word" of the owner; calling a height bound an instantiation would widen the rule, whose instantiations name the element type. The existing 21 harnesses already run each node kernel over every occupancy under the kernel's own precondition (`leaf_insert_remove_every_slot`, `split_every_incoming_edge`, `merge_every_fitting_occupancy`, the two borrows, `suffix_every_node_edge`); what is missing is that the callers establish that precondition, which is G2 to G4 |
| `instantiated-kani` on level loops | `search`, `Cursor::first`/`last`/`next`/`prev`, `plan_insert`, the rebalance loop of `remove_at`, `shrink_root`, `advance_owned`, `fix_border` and `try_split_off` walk one level per iteration through a pointer read from a node. A `cfg(kani)` loop contract havocs the loop variables; a havocked `Link` is an arbitrary address, and a loop invariant cannot state that it is a live node of the tree without the heap model above |
| rule A (`+local`), rule C (`+trust`) | Both need the contract's owner closed in `owner_closure.py`. No B-tree owner is closed. The G6 facts (`height>0`, `remaining>0`) come from a guard in the same function, the case of `Scratch::pop` (`scratch_pop_caller`, unit 8), which stayed stated; and the rows of those two contracts are the `unsafe fn` and its blocks, which also read nodes |
| rule D (`guarded-store`) | Admits exactly the one site of its pinned table |
| rule E, `instantiated-kani@method`, `pinned-drop-model`, `relaxed-projection`, `pinned-ownership-induction` | Each is limited by its approval to named types or contracts of units 2 and 9. |
| `trust-boundary` | No premise is an item of the fixed list. The node counts, indices and heights are library state; the user callback item (`Ord` returns) is already how `btree_search_node_caller` treats comparison replies and does not bound a count |
| restating a contract as `no-premise` | Considered for G6 only and not done: the maintained function would lose its `requires`, but the rows it is bound to (`unsafe fn take`, `unsafe fn shrink_root` and their blocks) call `Cursor::next`/`prev` and read `node::len`, `node::child`; the row would be reported as connected while the premise of the unsafe call stays unproved |

The marker-impl rows have no numeric premise to prove. Their obligation is
that the tree owns its nodes exclusively (item 2 with unique ownership). No
approved basis names it and they stay stated.

### Feasibility at a bounded instantiation, not run

A closure at `K = V = ()` over trees of height at most one (a root with up to
twelve leaves, at most 143 pairs) was not built or probed, so whether Kani
completes whole methods on such a fixture is not known. It would prove the
invariant for those trees only, the rows would have to carry that bound, and
no approved basis reports such a row. It is option 1 below.

### Row counts for this unit

| Disposition | Before | After |
| --- | ---: | ---: |
| `no-premise` (solver-and-source-connected when the contract is verified) | 4 | 4 |
| `premise-stated-not-proved` | 221 | 221 |
| total | 225 | 225 |

Rows left stated: all 221, for the reason of their group above.

### Checks

| Check | Result |
| --- | --- |
| `scripts/btree_bindings.check()` (phase pins, kernel envelopes, caller correspondence, 225 bindings) | pass |
| `bash scripts/verify.sh --check docs` | PASS (after `cargo fetch --locked`; the first run failed offline on the missing `proptest` package of the fresh container) |
| `python3 scripts/test_verify.py` | 98 tests OK (197 s), run on this tree before the docs check |
| Kani, Verus, `verify_btree.py`, `source_certificate.py`, `cargo test`, clippy, format | not run: no source, harness or script changed |

### Decisions for the owner

The unit cannot proceed under the approved bases. Any of the following needs
an owner decision; none was started.

1. *Bounded-shape Kani closure as a basis of its own.* Whole methods at
   `K = V = ()` (and one sized pair) from an arbitrary tree of height at most
   one or two, every count and index nondeterministic, reported under a new
   name that carries the height bound and does not unblock completion by
   itself unless the owner says so. Needs a tree fixture, a harness per constructor and writer
   (not counted yet) and a writer channel for pointer writes in the scanner.
2. *A separation-logic proof with VeriFast for every `K`, `V`.* VeriFast is
   already an auxiliary tool (`docs/verification/verifast.md`) and has
   recursive heap predicates, which is what items 1 to 4 need. It would have
   to be accepted as a basis for these rows; today it changes no disposition.
   Its recorded scaling limits and the trusted std overlay apply.
3. *Local-neighbourhood induction with Kani.* Harnesses over one node, its
   parent and siblings with every header word arbitrary, product callees
   replaced by precondition stubs, and the frame argued from the fixture
   (an access outside the allocated neighbourhood fails in Kani). It is a new
   proof form: the composition over levels is a hand induction, and item 2
   (level and kind) has no node-local statement.
4. *Leave the 221 rows stated* and record the tree invariant as the stated
   boundary of the B-tree.

### Direction of 2026-12-08: local induction with a checked extension, first milestone

After the stop above the owner chose a direction (recorded by the
coordinating session in "Unit 3 direction: local induction with a checked
extension", commit `1145040`): (A) node-local steps by actual-Rust Kani on the
real product functions at a symbolic node height, (B) a Verus proof on a
pointer-free tree model that the local steps give the whole-tree invariant at
every height, (C) the connection of A to B held by pins and controls, a trust
boundary of the projection kind. This subsection records the first milestone,
one path end to end: a leaf insert whose split propagates into the parent,
with the root split.

**No row changed.** `premise_status.py`, `DISPOSITIONS`, the binding lists and
the certificate counting are untouched; `scripts/btree_local.py` does not
import them and its report says `basis: none`. The 221 rows are still
`premise-stated-not-proved`.

**No product file changed.** New files: `src/collections/btree_map/local_proofs.rs`
and `local_fact_proofs.rs` (both reached only from the `cfg(kani)` module
`proofs.rs`, which gained two `mod` lines), `tools/direct-verus/btree-tree-model.rs`,
`scripts/btree_local.py`, and a test class in `scripts/test_verify.py`. No
machine-code comparison was needed: `proofs.rs` is declared under
`#[cfg(kani)]` in `btree_map.rs`, which did not change.

#### Part C first: one statement file for both tools

`local_fact_proofs.rs` defines a pointer-free snapshot of one node,

```text
Node { id, count, parent, parent_idx, kids: [usize; 12], kid_count: [usize; 12], linked: [bool; 12] }
```

(`id` and `kids` are addresses used as identities; `linked[i]` records that
child `i`'s header names this node and slot `i`), and the node-local
statements as executable predicates with a specification each:

| Predicate | Statement |
| --- | --- |
| `node_ok(n, internal)` | the node-local condition: `count <= 11`, and for an internal node every edge `0..=count` is non-null and `linked` |
| `split_post(old, left, right, mid, internal)` | `old.count == 11`, `left.count == mid`, `right.count == 10 - mid`, the header words of the node are unchanged, children `0..=mid` stay and children `mid+1..=11` are the right node's `0..=10-mid` with their counts, and both halves are `node_ok` |
| `insert_post(old, new, i, right, right_count, internal)` | `old.count < 11`, `i <= old.count`, `new.count == old.count + 1`, header unchanged, children `0..=i` stay, child `i+1` is `right`, children `i+1..=old.count` move up by one, and `new` is `node_ok` |

The file is compiled by both tools and by no product build. The Kani
harnesses call the executable predicates; the Verus entry includes the same
file by `#[path]`, proves every predicate equal to its `spec_*` form
(`ensures out == spec_split_post(..)` and so on, loops with invariants), and
uses the `spec_*` forms as the hypotheses of the model lemmas. So the
statement that Kani asserts and the statement that Verus assumes are one
text, and the equality of its executable and specification readings is
solver-checked.

#### Part A: node-local Kani steps on the real kernels

`local_proofs.rs`, at `K = V = ()`. A neighbourhood is one node from
`node::allocate`, of the kind of a free `height: usize` (no bound on the
height; only `height > 0` selects the kind), with its own `parent` and
`parent_idx` words arbitrary and not dereferenceable, and, when internal,
edges `0..=count` linked by `node::set_child` to child headers with arbitrary
counts of at most eleven. A child is its header alone (thirteen headers in
one untyped pool), so there is no grandchild and no parent object: an access
outside the neighbourhood fails in Kani. Each harness asserts `node_ok` of the
fixture (the precondition is established, not assumed), runs the real kernel
once, asserts the statement on the snapshots, and asserts the frame: the
header words of the node through `same_header` inside the statement, and the
count word of all thirteen pool headers unchanged.

| Harness (`collections::btree_map::proofs::local::`) | Real kernel | Assumptions | Asserted |
| --- | --- | --- | --- |
| `local_split_keeps_the_node_condition` | `node::split(node, mid, right, height)`, `mid = node::splitpoint(edge)` for every `edge` | none in the harness | `split_post`; the right node's parent words still empty; pool counts unchanged |
| `local_insert_keeps_the_node_condition` | `node::insert(node, index, (), (), right)` | `count < 11 && index <= count` (the kernel's precondition, which the model discharges) | `insert_post`; pool counts unchanged |
| `local_root_link_gives_the_node_condition` | `node::set_child(root, 0, child)` on a fresh internal root | `height > 0 && child_count <= 11` | `node_ok` at count zero with that child; root parent words empty; pool counts unchanged |

The fixture helper `pooled` assumes `count <= 11` for each child header (the
node-local condition of a child). Each harness has `kani::cover!` on both node
kinds (or on a height above one) and Kani reports every cover satisfied.

#### Part B: the tree model and the extension

`tools/direct-verus/btree-tree-model.rs`, `--no-cheating`, no `assume`, no
`external_body`. `Tree { count: nat, kids: Seq<Tree> }`; the invariant

```text
valid(t, h, root) = t.count <= 11 && (root || t.count >= 5)
    && if h == 0 { no kids } else { kids.len() == count + 1 && (root ==> count >= 1) && every kid valid at (h - 1, non-root) }
```

`m_split` and `m_insert` are the two kernels on a model node; `place` is one
level of `commit_insert` (insert if there is room, else split at
`splitpoint(e)` and insert into the half that holds the edge); `ins` runs
`place` along a root-to-leaf path and `insert_root` adds the root split.

| Theorem | Statement |
| --- | --- |
| `ins_keeps_valid` | for every `h`, every `valid(t, h, root)` and every path with edges inside the counts, `ins` returns a valid tree of height `h`, or two valid non-root halves |
| `insert_root_keeps_valid` | the tree after the whole insertion is `valid` as a root at height `h` or `h + 1` |
| `split_refines`, `insert_refines` | `spec_split_post` / `spec_insert_post` of node snapshots implies that the abstracted nodes are `m_split` / `m_insert` of the abstracted old node, for any assignment of subtrees to child addresses |
| `node_ok_is_model_node` | `spec_node_ok` gives the node part of `valid`: `count <= 11` and `count + 1` children |

The preconditions under which the model uses each operation are proved, not
assumed: `place` inserts only at `count < 11` and splits only at
`count == 11` with `mid` in 4..=6, which are the assumptions of the insert
harness and the fixture of the split harness.

#### What the connection trusts

`scripts/btree_local.py` checks text and is a review trigger, not a solver
proof. It pins the three files (sha256 of the comment-stripped text); checks
that the Kani module and the Verus entry include the same statement file;
that each harness runs its pinned kernel call once and has exactly the pinned
`assert!` and `kani::assume` lists (no other assumption in the file, no
`any_where`, no stub); that each predicate carries `ensures out == spec_..`;
that each `*_refines` lemma has exactly the statement as its `requires`; and
that the product bodies are the reviewed ones of `btree_callers.BODIES`
(`split`, `insert`, `set_child`, and the projected `commit_insert`,
`plan_insert`, `splitpoint`). Trusted, and to be stated with any row:

1. *The projection of the caller.* That `BTreeMap::commit_insert` with
   `plan_insert` performs `ins`/`insert_root` is read from the pinned bodies:
   the product walks bottom-up through `node::parent` and a spare per full
   node, the model recurses top-down. No tool runs `commit_insert` here. The
   existing maintained callers `btree_plan_caller` and
   `btree_commit_split_caller` verify the index arithmetic of one iteration
   over integers under the stated premises.
2. *The snapshot.* `snapshot` (harness code) reads the header and edge words
   into `Node`; that it reads them faithfully is review.
3. *The abstraction.* A child's subtree is identified by its address; the
   statements keep the identities and counts of the children, and that the
   kernels touch no grandchild is the Kani frame. Distinctness of the
   children (unique ownership) is not part of `node_ok`.
4. *The instantiation.* `K = V = ()`: header and edge words at every height
   and occupancy, not the moves of sized pairs (those are the existing
   `u8` kernel harnesses at leaf level) and not a solver proof for every `K`,
   `V`.
5. *Not in the model yet.* `len`, the cursor and iterator states, the
   `InsertPlan` (the spare count equals the full nodes of the path), the
   height bound `height < usize::BITS - 1` of `plan_insert`, key order (not a
   premise of any row).

#### Controls

| Part | Control | Defect | Result |
| --- | --- | --- | --- |
| A | `split-links-from-edge-one` | `split` relinks the right node from edge one (`fix(right, 1, n)`) | detected (Kani: failed check `split_post`, 111 s) |
| A | `split-keeps-one-more-pair` | `split` stores `mid + 1` as the left count | detected (Kani: failed check `split_post`, 82 s) |
| A | `insert-skips-the-relink` | `insert` starts its relink one edge late | detected (Kani: failed check `insert_post`, 172 s) |
| A | `root-link-wrong-index` | `set_child` stores `i + 1` as the parent index | detected (Kani: failed check `node_ok`, 13 s) |
| C | `statement-without-upper-children` | `spec_split_post` without the moved upper children | detected (Verus: 19 verified, 2 errors, 1 s) |
| C | `statement-without-right-child` | `spec_insert_post` without the new right child | detected (Verus: 19 verified, 2 errors, 1 s) |
| B | `model-without-occupancy-of-split` | `split_gives_halves` without `t.count == 11` | detected (Verus: 20 verified, 1 error, 1 s) |
| B | `model-invariant-floor-raised` | the occupancy floor of `valid` raised to six | detected (Verus: 20 verified, 1 error, 1 s) |
| C | `predicate-skips-last-edge` | `node_ok` stops one edge early | detected (Verus: 20 verified, 1 error, 1 s) |
| C | `statement-file-changed` | a conjunct removed from the statement file | refused by `btree_local.check` |
| C | `harness-assertion-dropped` | the `split_post` assertion removed from its harness (file re-pinned) | refused by `btree_local.check` |
| C | `harness-assumption-added` | `kani::assume(height == 0)` added to the split harness (re-pinned) | refused by `btree_local.check` |
| C | `model-hypothesis-widened` | `mid == 5` added to the `requires` of `split_refines` (re-pinned) | refused by `btree_local.check` |
| C | `model-reads-another-statement-file` | the Verus entry includes another file (re-pinned) | refused by `btree_local.check` |
| C | `product-kernel-changed` | `node::split` changed | refused by `btree_local.check` |
| C | `projected-body-changed` | `commit_insert` changed | refused by `btree_local.check` |

#### Runs (2026-12-08, this tree, 4 cores, 15 GB)

Each harness ran alone, one Kani process at a time, with nothing else
running; no benchmark ran. The numbers are those of the last campaign, on the
tree that also holds the merge statement and its two open harnesses.

| Run | Result | Time | Peak RSS of the largest child |
| --- | --- | ---: | ---: |
| `local_split_keeps_the_node_condition` | pass, 2 of 2 covers | 104 s | 3.0 GB |
| `local_insert_keeps_the_node_condition` | pass, 2 of 2 covers | 156 s | 4.0 GB |
| `local_root_link_gives_the_node_condition` | pass, 1 of 1 covers | 15 s | not measured separately (below the 4.0 GB of the run before it) |
| Verus `btree-tree-model.rs` (`--no-cheating`) | 21 verified, 0 errors | 2.0 s | 0.3 GB (run alone) |
| 4 Kani controls, 5 Verus controls, 7 text controls | all detected or refused | 379 s Kani, 6 s Verus | at most 4.0 GB |
| `python3 scripts/btree_local.py --kani --verus --controls` as a whole | `status: pass`, `complete: true` | the sum of the above | |
| `bash scripts/verify.sh` (quick: `test_verify.py`, `cargo fmt --all --check`, `cargo test --locked --offline --all-features`, clippy with all features and with none, `-D warnings`) | PASS; 101 script tests OK, 463 Rust tests passed (rerun on the final tree, with the merge statement and its open harnesses: the same totals) | 192 s for the script tests | |
| `python3 scripts/check_unsafe_inventory.py`, `btree_bindings.check()` | pass (608 blocks routed; 225 bindings) | | |
| `bash scripts/verify.sh --check docs` | PASS | | |
| not run: `verify_btree.py --kani`, `verify_direct_verus.py`, `source_certificate.py`, Miri | | | |

Earlier attempts in this session, kept as results: the first fixture (every
child a separate `node::allocate` object, the node kind chosen by a symbolic
layout) ran out of memory in CBMC's propositional conversion (15 GB machine;
not a pass); a typed pool `[MaybeUninit<Leaf<(), ()>>; 13]` aborted CBMC 6.11
with an internal invariant violation (`bits2expr`, a struct with zero-sized
arrays; not a pass); a whole-array `==` of the pool counts failed an unwinding
assertion in `memcmp` and was replaced by an element loop. The pool of
untyped header words is the form that verifies.

#### Does it scale, and the level-walking loops

- *Kernels.* Split (one node, thirteen child headers) takes about 1.7 minutes
  and 3 GB; insert about 2.5 minutes and 4 GB. `merge` does not fit in this
  form: see "Merge neighbourhood: out of memory" below. The steals touch the
  same neighbourhood and were not tried.
- *Model.* The whole model verifies in about a second. Removal needs the
  underflow path (`count == 4` transiently), which the invariant must admit
  inside an operation; not written yet.
- *Level loops: the working idea does not hold as stated.* "One loop step in
  A, the iteration in B" assumes Kani can run one iteration of the real loop.
  The loops of `search`, `Cursor::first`/`last`/`next`/`prev`, `plan_insert`,
  `commit_insert`, the rebalance loop of `remove_at`, `shrink_root`,
  `advance_owned` and `fix_border` are not functions of their own: Kani can
  run the whole function, which iterates `height` times for a symbolic height,
  or it needs a `cfg(kani)` loop contract, whose havoc turns the node pointer
  into an arbitrary address. What does hold is a three-way split: the
  kernels a loop body calls (`node::child`, `node::parent`, `node::len`, the
  seven movers) are local steps in A; the arithmetic of one iteration is the
  existing Verus maintained caller of that body
  (`btree_descend_caller`, `btree_cursor_step_caller`, `btree_plan_caller`,
  `btree_commit_split_caller`, `btree_rebalance_caller`, `btree_retire_chain_caller`,
  ...), proved for arbitrary header values under the tree premises; and the
  model in B supplies those premises at every iteration. The link between
  the loop body and its maintained caller is the existing whole-body text pin
  (`btree_callers.BODIES`). So for the loops, A proves kernels, not loop
  steps, and the loop body itself is on the projection side of the boundary.

#### Merge neighbourhood: out of memory (not a pass)

Tried after the milestone, as the first step toward removal. The statement
`merge_post` (the merged child holds the left children then the right
children, the parent loses separator `i` and its right edge, both nodes
`node_ok`, headers unchanged) is in the statement file and Verus proves its
predicate equal to `spec_merge_post` (21 verified with it). There is no model
operation for it yet. The harness body `merge_step` builds a real parent, two
real children at a free height, one header pool for the other siblings and one
for the children's children, and runs the real `node::merge`.

| Run (alone, 15 GB machine) | Result | Time | Peak RSS |
| --- | --- | ---: | ---: |
| one harness for every height (`local_merge_keeps_the_node_condition`, since split in two) | out of memory | 57 s | 13.6 GB |
| `local_merge_of_leaves_keeps_the_node_condition` (`height == 0`) | out of memory | 61 s | 13.6 GB |
| the same with `--no-array-field-sensitivity` | out of memory | 64 s | 13.6 GB |
| `local_merge_of_internal_nodes_keeps_the_node_condition` (`height > 0`) | not run | | |

All three died in CBMC's post-processing after symbolic execution (about 11 s)
and SSA conversion (about 12 s), with 243,887 program steps. The cause was not
isolated; nothing was read from generated code. What differs from the split
and insert neighbourhoods: three heap nodes and two pools instead of one or
two nodes and one pool, two edges read at a symbolic index (`child(parent, i)`
and `i + 1`), and a `free`. `scripts/btree_local.py` lists the two harnesses
under `OPEN` with this outcome; they are evidence of nothing, their
assumptions are pinned, and `--open` reruns them. Removal (merge, the steals,
`remove_leaf`, `shrink_root`) is therefore not started beyond this, and
whether a smaller neighbourhood (a fixed separator index per harness, the two
children as one pooled object, a machine with more memory) verifies is open.

#### Continuation: one separator index, and the insertion premises as model theorems

After the coordinating session recorded "Unit 3: exhaustive case split of a
local step" (one merge harness per separator index `0..=10`, applied by it and
reported to the owner; pooling the children and leaving removal out are not
admitted), a single case was probed first.

| Run (alone, 15 GB machine) | Result | Time | Peak RSS |
| --- | --- | ---: | ---: |
| leaf merge with the separator index fixed to 3 (probe; the committed harness keeps the free index) | out of memory | 92 s | 13.6 GB |

Measured sizes: 221,280 program steps, 13,765 verification conditions (6,317
after simplification); symbolic execution 11 s, SSA conversion 21 s,
post-processing 37 s; the process died in the SAT solver before CBMC printed
the variable and clause counts. For comparison the split harness, which
verifies in 3 GB, has 113,622 steps, 1,718,587 variables and 9,074,397
clauses. So the per-index split does not make the merge neighbourhood fit, and
merge stops here as instructed; the frame was not weakened. The eleven case
harnesses were not written.

Insertion work that needed no decision, in the model (24 verified, 0 errors):

| Theorem | Statement |
| --- | --- |
| `insert_premises_hold` | from `valid` and a path inside the counts, at every level of the path: the edge is at most 11, the count at most 11, an insert happens only with `count < 11` and `edge <= count`, a split only at `count == 11` with the product split point in 4..=6 and the edge inside the chosen half, and a node that has a parent lies below the top with its parent index inside the parent's counts. These are the `requires` of `btree_commit_split_caller`, `btree_plan_caller`, `btree_commit_fit_caller`, `btree_actual_insert` and `btree_actual_split`, except `height < usize::BITS`, which is a word of the map and not of the tree model |
| `fit_changes_one_leaf` | the fast path (`try_insert_at`, `commit_fit`): a leaf with room becomes `m_insert` of itself and the tree stays valid |

`try_insert_at` and `commit_fit` joined the projected bodies of the checker.
`bulk_push` (the third caller of `node::insert`) builds the rightmost spine and
needs its own model operation; it is not projected, so `btree_actual_insert`
still has an uncovered caller. Added control: `model-without-count-bound`
(`valid` without `count <= 11`: Verus reports 2 errors). The Kani harnesses,
the statement file and every product file are unchanged since the campaign
above, so Kani was not rerun for this step; the Verus side and all text
controls were (`btree_local.py --verus --controls`: pass, 6 Verus controls
detected, 7 text controls refused).

#### Continuation: packed construction (`bulk_push`) in the model

The third caller of `node::insert`. Between pushes a packed tree does not
have the occupancy floor (a full right border grows a pillar of empty nodes,
and `fix_packed_border` restores the floor afterwards), so this path keeps a
weaker model invariant, `loose(t, h)`: closed counts, uniform depth and
`count + 1` children, without the floor. Model, 32 verified, 0 errors:

| Theorem | Statement |
| --- | --- |
| `valid_is_loose` | `valid` implies `loose` |
| `pillar_is_loose` | `pillar(h)` (the model of `pillar_from_pool`) is `loose` at `h` |
| `push_keeps_loose` | `push` (append in the rightmost leaf with room, else at the lowest border node with room together with a new pillar) keeps `loose`; every `m_insert` it uses is at `count < 11` and edge `count`, the precondition of the insert harness |
| `push_root_keeps_loose` | with the root step (`set_child(parent, 0, n)`, then the insert at edge zero), the result is `loose` at `h` or `h + 1` |

`bulk_push` and `pillar_from_pool` joined the projected bodies. With this,
every product caller of `node::insert` (`commit_fit`, `commit_insert`,
`bulk_push`) is read as a model function whose uses of `m_insert` are under
proved preconditions. Not covered: `fix_packed_border` (it calls
`steal_left`, which is in the merge neighbourhood), the walk
`while h > 0 { last = child(n, 0) }` that finds the new rightmost leaf (a
level loop, projection side), `length < usize::MAX` and the path length bound
of `btree_bulk_push_caller` (words of the map). Added control
`model-push-into-full-node` (the border insert admitted at `count <= 11`:
Verus reports 1 error). Kani was not rerun: the harness file, the statement
file and the product files are unchanged. `btree_local.py --verus --controls`:
pass, 7 Verus controls detected, 7 text controls refused.

#### Continuation: the merge memory failure isolated; leaf merge verifies

The coordinating session recorded "Unit 3: the exhaustive case split may use
more than one bounded word" (a joint split over index and occupancies is
admitted; pooling stays not admitted) and asked for one fully fixed case
first, and for the cause if that did not fit. Every probe below is the leaf or
internal merge harness alone on the 15 GB machine. Probes E3 to E6, E10 and
E11 used a temporary edit of `node.rs` in the working tree to remove one
operation of `merge`; the file was restored from git after each and no such
edit was committed.

| Probe | Result | Time | Peak RSS |
| --- | --- | ---: | ---: |
| leaf (`assume(height == 0)`), index 3, left 5, right 5 fixed | out of memory | 86 s | 13.6 GB |
| E1: also the parent count fixed (only the child header counts free) | out of memory | 76 s | 13.6 GB |
| E2: E1 without the `node::merge` call (fixture and snapshots only) | completes (the statement fails, as it must) | 53 s | 2.4 GB |
| E3: E1, `merge` without `free(right, ..)` | out of memory | 86 s | 13.6 GB |
| E4: also without `fix(parent, ..)` | out of memory | 85 s | 13.6 GB |
| E5: also without the parent edge move | out of memory | 77 s | 13.6 GB |
| E6: also without the four pair moves | out of memory | 87 s | 13.6 GB |
| E7: unmodified `merge`, fixed words, the height a literal `0` | verified | 52 s | 1.6 GB |
| E8: unmodified `merge`, literal `0`, every other word free | verified | 189 s | 4.2 GB |
| E9: internal children (`assume(height > 0)`), index 3, left 5, right 5 fixed | out of memory | 95 s | 13.6 GB |
| E10: E9, `merge` without `fix(left, ..)` | out of memory | 88 s | 13.6 GB |
| E11: E9, `merge` without `edges(right, 0, left, ..)` | completes in memory (dereference checks fail, as the moved edges are missing) | 487 s | 9.6 GB |

Cause, as far as these runs show: the edge copy between the two children,
`edges(right, 0, left, start, n)`, a `ptr::copy` whose source and destination
are both pointers that `merge` read from the parent's edge array. With a
symbolic height CBMC encodes that copy even in the leaf case, where the
branch cannot run; with the literal `0` it is not encoded and the leaf case
verifies with every other word free. In the internal case the copy is real,
and one fully fixed case does not fit, so the admitted case split does not
help and the internal merge stops here. Not established: why this copy is so
much more expensive than the same-node and argument-pointer copies of split
and insert (no CBMC internals were read).

State of the merge step:

- `local_merge_of_leaves_keeps_the_node_condition` calls `merge_step(0)`.
  The literal is exactly the case `height == 0`, so no input is lost against
  the assumption it replaces. It is registered in `btree_local.STATEMENTS` as
  a part A row without a model lemma (`refines=None`): it verifies, its
  assertions and assumptions are pinned, and the control
  `merge-forgets-the-right-pairs` (`set_len(left, l)`) must be detected. It
  connects to no theorem, because the model has no merge operation yet.
- `local_merge_of_internal_nodes_keeps_the_node_condition` stays under `OPEN`
  with the outcome above.
Final campaign on this tree (`btree_local.py --kani --verus --controls`, run
alone): `status: pass`, `complete: true`. Kani: split pass 109 s / 3.0 GB,
insert pass 146 s / 4.0 GB, root-link pass 13 s, merge-leaves pass 217 s /
4.2 GB, every cover satisfied. Verus: 32 verified, 0 errors. Controls: 5 Kani
product mutations detected (the four above and `merge-forgets-the-right-pairs`,
172 s), 7 Verus weakenings detected, 7 text defects refused. `OPEN` holds one
harness (internal merge), which is not run by the campaign.

- The steals were not measured. Their multi-element edge copies stay inside
  one child (`edges(right, 0, right, 1, ..)`, `edges(right, 1, right, 0, r)`);
  only one edge word crosses between the children.

#### Continuation: solver probes for the internal merge, the steals, and the merge model

Coordination note of the coordinating session after the report at `66c6418`
(no owner decision): measure the steals, write the merge model, probe the
internal merge with a literal height and with other CBMC options, bounded, and
record every attempt. No assertion, harness scope or product file changed in
any probe; a probe edit fixed words of the fixture and was not committed.

Internal merge (`local_merge_of_internal_nodes_keeps_the_node_condition`),
each run alone on the 15 GB machine:

| Probe | Result | Time | Peak RSS |
| --- | --- | ---: | ---: |
| height a literal `1`, every other word free | out of memory | 88 s | 13.6 GB |
| literal `1`, index 3, left 5, right 5 fixed (default solver, CaDiCaL) | out of memory | 88 s | 13.6 GB |
| the same with `--slice-formula` | out of memory | 86 s | 13.6 GB |
| the same with `--arrays-uf-always` | out of memory | 91 s | 13.6 GB |
| the same with `--arrays-uf-never` | out of memory | 82 s | 13.6 GB |
| the same with `--object-bits 6` | fails at once (too few object bits; not a result) | 11 s | 0.4 GB |
| the same with `--solver kissat` | **verified** | 449 s | 6.4 GB |
| `assume(height > 0)`, index 3, left 5, right 5 fixed, `--solver kissat` | **verified** (1 of 2 covers, the other cover is outside the fixed case) | 866 s | 7.6 GB |
| `assume(height > 0)`, every word free, kissat | out of memory | 87 s | 7.7 GB |
| `assume(height > 0)`, index 3 fixed, occupancies free, kissat | out of memory | 113 s | 7.3 GB |
| `assume(height > 0)`, occupancies 5 and 5 fixed, index free, kissat | out of memory | 84 s | 7.6 GB |

So the memory was the SAT solver's for the fixed case: with Kissat (already
used in this repository for the partial-key B+ harnesses, for the same
reason) one fully fixed case verifies at a symbolic height in about 14
minutes. The height does not need a split: `merge` reads it only in
`height > 0` and, through `free`, in `layout(height)` (`height == 0`). But
neither partial split fits, so the exhaustive split would be over all three
words: 11 indices times the 66 occupancy pairs with `left + right + 1 <= 11`,
726 cases, about 175 hours at the measured time. That is far beyond a few
hours; the cases were not generated.

Steals (`steal_step`, the merge neighbourhood with a pool per child):

| Harness | Solver | Result | Time | Peak RSS |
| --- | --- | --- | ---: | ---: |
| `local_steal_left_of_leaves_keeps_the_node_condition` (literal `0`, every other word free) | default | verified, 2 of 2 covers | 114 s | 2.7 GB |
| `local_steal_right_of_leaves_keeps_the_node_condition` | default | verified, 2 of 2 covers | 127 s | 2.7 GB |
| `local_steal_left_of_internal_nodes_keeps_the_node_condition` (`assume(height > 0)`, every word free) | default | out of memory | 50 s | 13.6 GB |
| `local_steal_right_of_internal_nodes_keeps_the_node_condition` | default | out of memory | 55 s | 13.6 GB |
| `local_steal_left_of_internal_nodes_..` | kissat | not a pass: CBMC reports "external SAT solver has provided an unexpected response"; 816 checks SUCCESS, 156 with status ERROR, none FAILURE | 1,095 s | 7.3 GB (CBMC; the external solver is a separate process) |
| the same with `#[kani::unwind(16)]` (probe edit, not committed) | kissat | not a pass: the same solver response, 156 checks ERROR | 140 s | 7.3 GB |

Why the external solver gave no usable answer was not established (its own
memory use was not measured; the machine has 15 GB for both processes).

The statements `steal_left_post`, `steal_right_post` and their parent part
`steal_parent` are in the statement file; Verus proves each predicate equal
to its specification. The two leaf harnesses are part A rows without a model
lemma, each with a Kani control; the two internal harnesses are under `OPEN`.

Merge in the model (37 verified, 0 errors in all):

| Theorem | Statement |
| --- | --- |
| `merge_keeps_loose` | at every height, `m_merge(p, i)` of a `loose` parent whose two children fit in one node is `loose` (the parent's occupancy floor is the caller's next step) |
| `merge_refines` | `spec_merge_post` implies `m_merge` on the abstracted nodes. Beside the statement it takes the bookkeeping of the abstraction as hypotheses: the two children and the merged child are abstracted from their snapshots, and every other sibling keeps its subtree. The last one holds when the parent's children are distinct nodes, which the node-local condition does not state; so this lemma is not registered as the refinement of a part A row |

Final campaign on this tree (`btree_local.py --kani --verus --controls`, run
alone, default solver): `status: pass`, `complete: true`. Kani, every cover
satisfied: split 121 s / 3.0 GB, insert 185 s / 4.0 GB, root-link 15 s,
merge-leaves 238 s / 4.2 GB, steal-left-leaves 131 s, steal-right-leaves
166 s (the last two not above 4.2 GB). Verus: 37 verified, 0 errors.
Controls: 7 Kani product mutations detected (new:
`steal-left-keeps-the-left-count`, `steal-right-keeps-the-right-count`), 8
Verus weakenings detected (new: `model-merge-of-an-overfull-pair`), 7 text
defects refused. `OPEN` holds three harnesses (internal merge, internal
steals), which the campaign does not run.

#### Probe: a verified contract of `node::edges` in place of its body, and fixed-case steals

Asked by the coordinating session after the report at `5c903ad`
(measurement only, nothing adopted). The probe edits (attributes and two
`cfg(kani)` helpers on `node::edges`, a proof module in `node.rs`, a
`stub_verified` attribute and fixed fixture words in the harness file) were
reverted from git afterwards; nothing of them is committed.

The contract, written as `cfg_attr(kani, ...)` attributes on the product
function:

```text
requires  from <= 12 && n <= 12 - from && to <= 12 && n <= 12 - to
modifies  slice_from_raw_parts_mut(edge(dst, to).cast::<usize>(), n)
ensures   for every j < n: the word at edge(dst, to + j) equals old(the word at edge(src, from + j))
```

| Run (alone, 15 GB, Kani 0.68, `-Z function-contracts`) | Result | Time | Peak RSS |
| --- | --- | ---: | ---: |
| `#[kani::proof_for_contract(edges)]` on the real body: two real internal nodes, source and destination the same node or different nodes, `from`, `to`, `n` free | verified | 71 s | 1.7 GB |
| internal merge with `#[kani::stub_verified(node::edges)]`, write set typed `*mut [Link]` | Kani compiler panic (it needs `kani::Arbitrary` for `NonNull<Leaf>` to havoc the write set); not a result | 6 s | |
| the same without `-Z stubbing` | refused: `stub_verified` needs the `stubbing` feature | 6 s | |
| internal merge, verified stub (write set typed as words), every word free, default solver | **timeout** at the 45 minute limit set for the probe; no out-of-memory; 8,276,229 variables, 40,785,351 clauses; two solver calls finished (255 s, 566 s) | 2,700 s | not recorded (killed) |
| internal merge, verified stub, index 3, left 5, right 5 fixed, default solver | verified (1 of 2 covers; the other is outside the fixed case) | 585 s | 11.0 GB |

Findings. Kani 0.68 accepts the contract on this signature (a generic
`unsafe fn` over raw node pointers, a `modifies` on a pointer span of symbolic
length, `old()` over the twelve source words read by a helper) and proves it
against the real body, including the overlapping same-node case. The
replacement then removes the copy from the merge harness, but the free-word
harness still does not finish in 45 minutes, so the copy is not the only
cost; the fixed case verifies without Kissat. What would sit on the product
file: three `cfg_attr(kani, ..)` attributes on `edges`, two `cfg(kani)`
helper functions (the twelve-word read and the comparison loop), a
`cfg(kani)` proof module, and, in this probe, `edges` made `pub(super)` so
that the harness in `proofs/` can name it in `stub_verified` (whether a
private path can be named was not tried). The visibility change is the only
part that is not `cfg(kani)`-only; a machine-code comparison was not run
because nothing was kept.

Fixed-case internal steals with Kissat (index 3, left 5, right 5; no
contract, the real `edges`):

| Harness | Result | Time | Peak RSS (CBMC) |
| --- | --- | ---: | ---: |
| `local_steal_left_of_internal_nodes_..` | verified, 2 of 2 covers | 999 s | 7.3 GB |
| `local_steal_right_of_internal_nodes_..` | verified, 2 of 2 covers | 1,157 s | 7.9 GB |

So the internal steals behave like the internal merge: one fully fixed case
verifies in 17 to 19 minutes with Kissat, the free-word harness does not.
The occupancy pairs of a steal are `0 < left <= 11, right < 11` (121) and the
mirror image, times 11 indices: 1,331 cases per direction at this time, far
beyond a few hours. No case was generated.

#### Probe: two verified contracts (`edges` and `fix`) composed

Asked by the coordinating session after the report at `09c5ba6`
(measurement only; probe edits reverted from git, nothing committed). `fix`
got a contract beside the one of `edges`:

```text
requires  from <= to && to <= 11
modifies  for each of the twelve slots: the parent word and the index word of the child in that slot
          (of the child at `from` when the slot is outside from..=to), and the edge words from..=to
ensures   every child in from..=to has parent == node and index == its slot; the edge words are unchanged
```

The edge words are in the write set because `fix` calls `set_child`, which
rewrites each edge with the value it holds; the first contract without them
failed its proof ("Check that *dst is assignable"). The validity of the
children is not in the `requires`; the proof harness supplies twelve valid
child headers.

| Run (alone, 15 GB, `-Z function-contracts -Z stubbing`) | Result | Time | Peak RSS |
| --- | --- | ---: | ---: |
| `proof_for_contract(edges)`, private path, helpers private | verified | 68 s | 1.7 GB |
| `proof_for_contract(fix)`, first contract (no edge words in the write set) | failed: the edge write is outside the write set | 148 s | 2.3 GB |
| `proof_for_contract(fix)`, contract above | verified | 177 s | 2.6 GB |
| internal merge with `stub_verified(node::edges)` and `stub_verified(node::fix)`, every word free, default solver | out of memory | 109 s | 13.6 GB |
| the same, occupancies 5 and 5 fixed, index free, default solver | out of memory | 109 s | 13.6 GB |
| the same, occupancies fixed, index free, `--solver kissat` | timeout at the 45 minute limit; no out-of-memory; eight solver calls finished | 2,700 s | not recorded (killed) |

Findings. `stub_verified` can name the private functions `node::edges` and
`node::fix` from the harness module under `proofs/`; no `pub(super)` is
needed, so everything on the product file would be `cfg(kani)` items and
`cfg_attr(kani, ..)` attributes. Composing the two contracts does not help:
with `fix` replaced as well, the free-word harness runs out of memory where
the `edges`-only replacement ran into the time limit, and the "index free,
occupancies fixed" form is negative with both solvers. Per the limits set for
the probe, the steals were not run this way and the remove-one isolation of
the remaining callees was not started (it applies when a harness "does not
finish"; here the replacement itself made memory worse, which points at the
cost of the `fix` replacement: 24 write targets reached through pointers
read from the node, not at a remaining callee. That reading is not
confirmed by a measurement).

#### Internal-children forms by the model, Kani samples, and the prepared campaign (owner decision of 2026-12-08)

The owner chose option (b) for the internal-children merge and steals
("Owner decisions of 2026-12-08: `Send`/`Sync` direction and the B-tree
internal-children forms", item 2, recorded in `6860804`): they close by the
Verus model with its source text pins, Kani runs a few boundary cases of the
real product code as **samples**, the certificate names them with a basis
that says so, and the exhaustive campaign is prepared but run only on the
owner's go-ahead. No row moves before the rule text is confirmed.

**Model.** `tools/direct-verus/btree-tree-model.rs`, 42 verified, 0 errors:

| Theorem | Statement |
| --- | --- |
| `merge_keeps_loose` | (as before) `m_merge` keeps `loose` at every height |
| `steal_left_keeps_loose`, `steal_right_keeps_loose` | `m_steal_left` / `m_steal_right` (one pair and, for internal children, the boundary child move through the separator) keep `loose` at every height, under the kernel preconditions (the giving child non-empty, the receiving child not full) |
| `merge_refines`, `steal_left_refines`, `steal_right_refines` | the statement of each kernel implies the model operation on the abstracted nodes, with the bookkeeping of the abstraction as hypotheses (the old and new subtree of each named child; the other siblings keep theirs) |

The bookkeeping hypotheses need the children of a node to be distinct nodes,
which the node-local condition does not state yet (item 7 below).

**Case range, one text.** The case words of the internal forms are now
parameters of the step bodies `merge_step` and `steal_step`, which assume
exactly `case_admitted(kind, index, left, right)` (statement file) and a free
parent count above the index; the earlier free-word harnesses pass
`kani::any()` for the three words, so their input set is unchanged (the old
two assumptions are the same predicate, written out). `btree_local.py` pins
the compacted body of `case_admitted` (`CASE_RANGE`) and its Python reading,
which the campaign enumerates: 726 merge cases and 1,331 per steal, 3,388.

**Samples (Kani, real kernels, free height above zero, Kissat).** Chosen at
the boundaries of the case words: the first and last separator (index 0 and
10), an empty child against the largest occupancy that admits it, and the one
case deletion actually produces for merge (an underflowing child of 4 pairs
with a minimal sibling of 5):

| Sample harness | (index, left, right) | Why |
| --- | --- | --- |
| `sample_merge_internal_first_separator_empty_left` | (0, 0, 10) | first separator; empty left, largest right that fits |
| `sample_merge_internal_last_separator_empty_right` | (10, 10, 0) | last separator; mirror image |
| `sample_merge_internal_deletion_underflow` | (5, 4, 5) | the merge that deletion performs (4 + 5 + 1 pairs) |
| `sample_steal_left_internal_full_into_empty` | (10, 11, 0) | last separator; full giver, empty receiver |
| `sample_steal_left_internal_last_pair` | (0, 1, 10) | first separator; giver with one pair, fullest receiver |
| `sample_steal_right_internal_full_into_empty` | (0, 0, 11) | mirror of the full-into-empty steal |
| `sample_steal_right_internal_last_pair` | (10, 10, 1) | mirror of the last-pair steal |

`btree_local.SAMPLES` pins each body (exactly the literal call after
`assume(height > 0)`) and refuses a sample outside `case_admitted`. Results
are under "Runs" below. A sample is evidence for its own case only.

**Prepared campaign (not run).** `scripts/btree_campaign.py`:

- `--list` prints the 3,388 case ids; `check_cases` refuses a list that is
  not exactly the range (missing, extra, repeated or changed case);
- one case is one Kani run of `campaign::campaign_case`, a harness compiled
  only under `--cfg jzap_btree_case`, which `include!`s the file of four case
  constants that the runner writes and names in `JZAP_BTREE_CASE`; the step
  body is the same as the samples' and the free-word harnesses';
- `--run --shard k/n --results FILE` runs every n-th case from k and appends
  one JSON line per case (outcome `pass`, `fail`, `out-of-memory`, `timeout`,
  `build-error` or `tool-error`, time, peak memory, log path, tool versions,
  source digest); a rerun skips the cases already passed on the same source
  digest (`--retry` also reruns the other outcomes);
- `--summary FILE...` merges result files from any number of machines and
  reports the campaign complete only when every case passed on the current
  source digest;
- `--dry-run` prints the selection and the exact command and environment.

Exact command per case: `JZAP_BTREE_CASE=<case file> RUSTFLAGS="--cfg
jzap_btree_case" cargo kani --lib --exact --harness
collections::btree_map::proofs::local::campaign::campaign_case -Z
unstable-options --solver kissat --cbmc-args --object-bits 10`, Kani 0.68.0
with CBMC 6.11.0 and Rust 1.95.0 as installed here. Measured cost on one
4-core, 15 GB machine: 14 to 19 minutes and 7 to 8 GB per case, about 900
machine-hours in all. One case was run through the runner as a check of the
mechanism (below); no other case was run.

#### Draft rule text for a new basis

Direction approved by the owner on 2026-12-08; rule text awaiting owner
confirmation. Until it is confirmed no row has this basis.

**`local-induction@projection`.** A basis of its own, reported under this
name and count and never merged into `solver-and-source-connected`,
`instantiated-kani` (any form), `trust-boundary` or any other basis. It is
not a solver proof of the product: a Kani proof of node-local steps for a
listed instantiation and a Verus proof on a model are joined by a reviewed
projection. A contract (or a row listed in `ROW_BASES`) has it only when
`scripts/btree_local.py` establishes all of:

1. *Local steps (actual-Rust Kani).* Every node kernel that the row's product
   function calls is run by a registered harness on a node neighbourhood whose
   node height is a free value, with every header word outside the node-local
   condition arbitrary. The harness asserts the node-local condition of its
   fixture, asserts the statement of the kernel, and asserts the frame (the
   header words of every object of the neighbourhood that the statement does
   not name are unchanged; nothing else is allocated). Its `kani::assume` list
   is exactly the pinned precondition of the statement. Every `kani::cover!`
   is satisfied. A callee may be replaced only by a precondition stub in the
   manner of rule A.
2. *Extension (Verus).* On a pointer-free recursive tree, with
   `--no-cheating` and no `assume`/`external_body`: the model operations
   keep the whole-tree invariant at every height; each use of a model
   operation is under a proved precondition that is the harness's pinned
   assumption; and the premise of the row's contract is proved from the
   whole-tree invariant at the model position that corresponds to the row.
3. *One statement text.* The statements are one file compiled by both tools:
   the harness asserts its executable predicates, Verus proves each predicate
   equal to its specification and proves that the specification implies the
   model operation. The checker pins the file, the harness assertion and
   assumption lists, and the hypotheses of the model lemmas.
4. *Projection (reviewed, not proved).* The product function that composes
   the kernels has its whole body pinned (`btree_callers.BODIES`) and is
   listed with the model function it is read as. This is the trust boundary
   of the basis, of the kind of the existing projection models with their
   source bindings.
5. *Controls.* For every statement: a product-body mutation that its harness
   reports as a failed check; a weakened statement that the model lemmas
   refuse; a weakened model that the extension refuses; and the text defects
   of the checker (changed statement file, dropped assertion, added
   assumption, widened hypothesis, another statement file, changed kernel,
   changed projected body), each refused. A compile error or a resource
   failure is not a detection.
6. *Coverage of a contract.* A contract gets the basis only when every
   product caller of its kernel is projected in (4); otherwise only the
   listed rows do, and the rest stay stated.
7. *Report.* The certificate lists each row with the instantiation of its
   harnesses (`K = V = ()`, free height), the statements, the model theorem
   and the projected bodies. Whether rows of this basis block completion is
   for the owner to set.

Trusted and stated with every row: items 1 to 4 of "What the connection
trusts" above, Kani's own boundary (its model of `core`, CBMC) and the fixed
compiler item.

Open points for the owner in this text: the name; whether a row of this
basis blocks completion; whether `K = V = ()` alone suffices or a sized pair
is required for the kernels that move pairs; and whether the existing
maintained callers may serve as the per-iteration step of the level loops
(the three-way split above).

#### State of the milestone against the rows

No contract is covered yet even under the draft: `node::insert` has callers
outside this path (`commit_fit`, `bulk_push`, the root case of
`commit_insert`), and the premises of the `commit_insert` rows
(`btree_commit_split_caller`: `edge<=11`, `level<height`, `parent_index<=11`)
are not yet stated as theorems of the model at the projected positions (item
2, last clause). The milestone shows the three parts working together on one
path; it does not close a row.

#### Runs for the owner decision of 2026-12-08 (samples, campaign check, final campaign)

Each Kani run alone on the 15 GB machine unless said otherwise. A sample is
evidence for its own case only.

**Samples as committed, Kissat** (`btree_local.py --samples`; the steal step
body is unchanged since; the merge step body gained one cover afterwards, see
below). Memory is the maximum over the sample runs so far (CBMC only; the
external Kissat process is not counted).

| Sample | Case | Result | Time |
| --- | --- | --- | ---: |
| `sample_merge_internal_first_separator_empty_left` | (0, 0, 10) | out of memory (CBMC about 7 GB plus Kissat) | 106 s |
| `sample_merge_internal_last_separator_empty_right` | (10, 10, 0) | out of memory | 104 s |
| `sample_merge_internal_deletion_underflow` | (5, 4, 5) | out of memory | 116 s |
| `sample_steal_left_internal_full_into_empty` | (10, 11, 0) | verified, 1 of 2 covers | 785 s |
| `sample_steal_left_internal_last_pair` | (0, 1, 10) | verified, 2 of 2 covers | 998 s |
| `sample_steal_right_internal_full_into_empty` | (0, 0, 11) | verified, 2 of 2 covers | 1,249 s |
| `sample_steal_right_internal_last_pair` | (10, 10, 1) | verified, 1 of 2 covers | 910 s |

The merge samples fit with Kissat only once before (the probe of `66c6418`,
866 s at a fixed case): CBMC holds about 6 to 7 GB while the external solver
runs, and the two together reach the 15 GB limit. **So the merge samples do
not verify in the committed form on this machine.**

**Merge samples with the verified `edges` contract (probe; not committed).**
The contract of the earlier probe (`cfg_attr(kani, ..)` attributes and two
`cfg(kani)` helpers on `node::edges` in `node.rs`, its `proof_for_contract`
harness, and `stub_verified(node::edges)` on the three merge samples),
default solver; the edits were reverted from git after the runs:

| Run | Result | Time | Peak RSS |
| --- | --- | ---: | ---: |
| `proof_for_contract(edges)` | verified | 77 s (71 s on a rerun) | 1.7 GB |
| merge sample (0, 0, 10) | verified, 2 of 2 covers | 631 s | 10.8 GB |
| merge sample (10, 10, 0), step body with two covers | verified, but **0 of 2 covers**: both covers are unsatisfiable at this case, so the run does not show that the success path was reached; not counted | 612 s | 10.5 GB |
| merge sample (10, 10, 0), step body with the third cover | verified, 1 of 3 covers | 523 s | 10.4 GB |
| merge sample (5, 4, 5) | verified, 1 of 2 covers | 570 s | 10.9 GB |

A first attempt of this probe omitted the `proof_for_contract` harness, and
Kani refused `stub_verified` at compile time; that was a setup error, not a
result.

**Cover fix.** At index 10 with a non-empty left child both covers of
`merge_step` are unsatisfiable, so such a case could never show that the
success path was reached, in a sample or in the campaign (55 merge cases).
`merge_step` now has a third cover, `left_count + right_count < 11`, which
holds on the success path of every admitted case. The campaign counts a case
as `pass` only with at least one satisfied cover. The steal step has a
satisfiable cover at every case and was not changed.

**Campaign runner check.** Two single cases through
`btree_campaign.py --run --only`:

| Case | Result | Time | Peak RSS |
| --- | --- | ---: | ---: |
| `merge-i03-l05-r05` | out of memory; not a clean measurement (a docs check and the script tests ran at the same time) | 132 s | 7.1 GB |
| `steal-left-i03-l05-r05` | `pass` | 1,003 s | 7.0 GB |

**Final local campaign** (`btree_local.py --kani --verus --controls`, alone,
on the committed tree with the third cover): `status: pass`,
`complete: true`. Kani, every cover satisfied: split 133 s / 2.9 GB, insert
206 s / 4.0 GB, root-link 20 s, merge-leaves 315 s / 4.2 GB (3 of 3 covers),
steal-left-leaves 123 s, steal-right-leaves 157 s. Verus 42 verified, 0
errors. Controls: 7 Kani product mutations detected, 9 Verus weakenings
detected (new: `model-steal-from-an-empty-left-child`), 7 text defects
refused. `bash scripts/verify.sh` (quick): PASS; 119 script tests OK (405 s),
`cargo fmt`, `cargo test --all-features` 463 passed and 0 failed, clippy with
all and with no features (`-D warnings`). Not run: `verify_btree.py --kani`,
`verify_direct_verus.py`, `source_certificate.py`, Miri.

**What a decision is needed for.** The merge samples verify only with the
`edges` contract on the product file (three `cfg_attr(kani, ..)` attributes,
two `cfg(kani)` helpers and a `cfg(kani)` proof module, all in `node.rs`;
private paths are accepted, no visibility change). Committing that needs the
"`cfg(kani)`-only annotation with a machine-code identity check" extended from
loop invariants to a function contract, which the coordinating session said
it would take to the owner. Without it the three merge samples stay
out-of-memory results in the committed form.

#### The `edges` contract committed, and the samples rerun (owner decision of 2026-12-09, item 1)

The owner approved one Kani function contract on `node.rs` ("Owner decisions
of 2026-12-09", item 1, recorded in `10142d6`). Applied here:

- `src/collections/btree_map/node.rs` gained three `cfg_attr(kani, ..)`
  attributes on `edges` (`requires` both spans inside the twelve slots,
  `modifies` the destination span as words, `ensures` every destination word
  equals the old source word), two `cfg(kani)` helpers
  (`contract_edge_words`, `contract_edges_copied`) and the `cfg(kani)` module
  `contract_proofs` with the `proof_for_contract` harness
  `edges_meets_its_contract`. No line was removed or changed; no visibility
  changed (`stub_verified` names the private function); the unsafe-site
  inventory of `node.rs` is unchanged (55 rows), and the review seal of
  `node.rs` in `scripts/btree_bindings.py` was updated for it.
- The three merge samples carry `#[kani::stub_verified(node::edges)]`.
  `btree_local.check` admits exactly that stub on exactly those samples
  (`CONTRACT_SAMPLES`); two new text controls refuse another stubbed function
  and the stub on an unlisted sample. `btree_local.py --samples` runs the
  contract proof first and does not run the merge samples unless it
  verifies.

**Machine-code identity.** The recorded conditions name `bytecheck.sh` and
the commit `72c1872`. Correction (2026-12-09): `72c1872` does exist on
`origin` (a unit 2 commit, "Record rule F and the Verus ghost-state probe of
unit 2"); this session's clone is shallow and did not contain it, so the
earlier statement that it does not exist was wrong. `bytecheck.sh` is the
coordinating session's local wrapper and covers no B-tree executable. The
coordinator corrected the record (`d069a76`) and accepted the check below. The check was run in the form of rule F, against the head
before the contract (`35bb20d`, the merge of `10142d6` into this branch):
release builds with `RUSTFLAGS="-C symbol-mangling-version=v0"`, a fresh
target directory for every build, all in the same directory, of the five
rule F executables and the two B-tree executables of
`tools/throughput-analysis`.

| Executable | base vs new (`cmp`) | base vs base rebuilt (`cmp`) | `codegen_diff.py` base vs new | control |
| --- | --- | --- | --- | --- |
| `deque` | identical | identical | 691 same, 0 different | 0 different (no B-tree code) |
| `jzap-throughput-analysis` | identical | identical | 834 same, 0 different | 0 different (no B-tree code) |
| `string` | identical | identical | 706 same, 0 different | 0 different (no B-tree code) |
| `binary_heap` | identical | identical | 645 same, 0 different | 0 different (no B-tree code) |
| `scratch_slice` | identical | identical | 573 same, 0 different | 0 different (no B-tree code) |
| `btree` | identical | identical | 749 same, 0 different | **37 different** |
| `btree_set` | identical | identical | 833 same, 0 different | **79 different** |

The control adds `#[inline(never)]` to `edges` outside `cfg(kani)`; the check
reports it in both executables that contain the B-tree. A first attempt of
this check reused the build directory with `cargo clean -p` failures masked,
which could have compared stale builds; it was discarded and the table is
from the rerun with a fresh target directory per build.

**Runs** (each alone, 15 GB machine; memory is the maximum over the sample
runs so far, CBMC only):

| Run | Result | Time |
| --- | --- | ---: |
| `edges_meets_its_contract` (alone, before any sample) | verified | 75 s; 47 s in the samples run |
| merge sample (0, 0, 10), contract stub, default solver | verified, 3 of 3 covers | 469 s |
| merge sample (10, 10, 0) | verified, 1 of 3 covers | 391 s |
| merge sample (5, 4, 5) | verified, 2 of 3 covers | 450 s |
| steal-left (10, 11, 0), Kissat | verified, 1 of 2 covers | 838 s |
| steal-left (0, 1, 10) | verified, 2 of 2 covers | 924 s |
| steal-right (0, 0, 11) | verified, 2 of 2 covers | 608 s |
| steal-right (10, 10, 1) | verified, 1 of 2 covers | 699 s |

Peak memory of the merge samples about 11 GB. All seven samples now verify
in the committed form. They remain samples under the draft basis
`model-projection@sampled-kani`, whose rule text is open; no row moved.

**Final checks on this tree** (each alone): `btree_local.py --kani --verus
--controls`: `status: pass`, `complete: true`; split 117 s / 3.1 GB, insert
173 s / 4.3 GB, root-link 16 s, merge-leaves 212 s / 4.4 GB (3 of 3 covers),
steal-left-leaves 124 s, steal-right-leaves 107 s; Verus 42 verified, 0
errors; 7 Kani product mutations and 9 Verus weakenings detected, 9 text
defects refused. `bash scripts/verify.sh` (quick): PASS; 120 script tests OK
(355 s), `cargo fmt`, `cargo test --all-features` 463 passed and 0 failed,
clippy with all and with no features. `btree_bindings.check()`: 225
bindings. Not run: `verify_btree.py --kani`, `verify_direct_verus.py`,
`source_certificate.py`, Miri, the exhaustive campaign.

#### Draft rule text, second version (open items 1 to 5 and 7)

Draft for the owner, prepared on 2026-12-08 after the owner's decision on the
internal-children forms. Not confirmed; no row has either basis, and
`premise_status.py`, `DISPOSITIONS` and the certificate counting are
unchanged. It replaces the open points of the first draft above with a
proposal for each; the first draft's seven conditions stay as written except
where this text changes them.

**Two bases, two names.** The internal-children forms must carry a name that
says their Kani evidence is sampled, so the draft splits the basis:

| Name | Kani evidence for each kernel the row's function calls | Model and connection |
| --- | --- | --- |
| `local-induction@projection` | exhaustive over every word of the neighbourhood, at a free height (the current split, insert, root-link harnesses and the leaf forms of merge and the steals) | conditions 2 to 6 of the first draft |
| `model-projection@sampled-kani` | for the internal-children merge and steals: the pinned samples, each verified, reported as samples; the exhaustive campaign listed with its status (`not run`, `partial n of 3,388`, `complete on <digest>`) | the same conditions 2 to 6; the step of the model that the samples stand for is the operation proved by `*_keeps_loose` and `*_refines` |

A row whose function calls any internal-children form gets
`model-projection@sampled-kani`; a row whose kernels are all exhaustively
covered gets `local-induction@projection`. Neither is merged into the other,
into `instantiated-kani` (any form) or into `solver-and-source-connected`. If
the campaign completes on the current source digest, the owner may move the
rows of the second name to the first; until then the certificate prints the
campaign status beside every such row.

**Item 1, conditions changed or added.**

- Condition 1 (local steps) also admits the exhaustive case split recorded in
  `9065ae2` and `7bab3a8`: a step body taking bounded case words, its range a
  predicate of the statement file pinned by the checker, enumerated exactly,
  with a missing-case control. Every harness of condition 1 must have at
  least one satisfied cover; a fixed case may leave another cover
  unsatisfiable.
- New condition 8 (samples), for `model-projection@sampled-kani` only: each
  sample harness is pinned to exactly one admitted case at a free height
  above zero, verifies, and is reported with its case. Samples never count
  toward condition 1.
- Condition 3 adds: the case predicate is in the statement file.

**Item 2, completion.** Proposal: rows of both bases are reported under their
own names and counts and do not block completion, as with the other named
bases; `model-projection@sampled-kani` rows are additionally flagged in the
certificate summary as "sampled", with the campaign status. Alternative for
the owner: the second name blocks completion until the campaign is complete.

**Item 3, instantiation.** Proposal: `K = V = ()` suffices for these rows. The
premises of the 53 contracts are counts, indices, heights and shape, all in
header and edge words, which do not depend on `K` and `V`. The moves of sized
pairs are covered at leaf level by the existing `u8` kernel harnesses
(`leaf_insert_remove_every_slot`, `split_every_incoming_edge`,
`merge_every_fitting_occupancy`, the two borrows, `suffix_every_node_edge`).
The instantiation is printed with each row.

**Item 4, level loops.** Proposal: a loop that walks levels (`search`,
`Cursor::first`, `last`, `next`, `prev`, `plan_insert`, `commit_insert`, the
rebalance loop of `remove_at`, `shrink_root`, `advance_owned`, `fix_border`,
`bulk_push`) is covered by three parts, each listed with the row: the kernels
its body calls (condition 1); the arithmetic of one iteration by the existing
Verus maintained caller of that body (`btree_callers.CALLERS`, the whole-body
text pin `btree_callers.BODIES`); and the premises of that maintained caller
at every iteration as a theorem of the model (condition 2). The loop body
itself is on the projection side (condition 4). Kani cannot run one
iteration of these loops (measured; see the first milestone subsection).

**Item 5, map words.** `BTreeMap::height < usize::BITS` and `len` are words of
the map, not of the tree model. Proposal: an owner closure of `BTreeMap` over
`root`, `height`, `len` in the manner of `scripts/owner_closure.py`: the
scanner-pinned writer set (`new_in`, `clear`, `commit_fit`, `commit_insert`,
`remove_at`, `shrink_root`, `bulk_push`, `pillar_from_pool`, `try_append`,
`try_split_off`, the three clones, `into_iter`), each writer mapped to a
harness or to a model theorem that shows `height < usize::BITS - 1` before a
root split (`plan_insert` refuses at `usize::BITS - 1`) and `len` equal to
the number of pairs of the model tree. Not built; it would be a new owner in
the existing closure mechanism, not a new rule.

**Item 7, distinct children.** Proposal: add to the node-local condition
"the children `0..=count` of an internal node are pairwise distinct", as an
executable predicate in the statement file asserted by every harness on its
snapshots (no product change), and derive from it the bookkeeping hypotheses
of `merge_refines` and the steal refinements, so that these lemmas take only
the statement. Not built.

**What a confirmed text would still need before any row moves:** the mapping
of each of the 221 rows to its kernels, maintained callers and model theorem
(not built), items 5 and 7 built and verified, and the checker extended to
grant the basis per row with its controls.

#### Item 7 built and verified, and the 221-row mapping (2026-12-09)

**Item 7.** The node-local condition `spec_node_ok` and its executable
predicate `node_ok` now also require that the children `0..=count` of an
internal node are pairwise distinct (`spec_kids_distinct` / `kids_distinct`,
a nested loop with invariants, `ensures out == spec_kids_distinct(n)`). Every
local harness asserts the condition on its snapshots, so the Kani steps now
check distinctness after split, insert, root link, merge and the steals of
leaves. The refinement lemmas `merge_refines`, `steal_left_refines` and
`steal_right_refines` take only the statement plus the abstraction of the two
children; the frame of the other children follows from the distinct children
of the parent. The earlier extra hypothesis on the old parent was redundant
and is removed. No product file changed in this step.

Kani has no mutation control that removes distinctness alone: a linked child
(parent pointer and index equal to its slot) is already distinct from the
other linked children, so a kernel that duplicated a child would also break
the link check. The two Verus controls below show that the predicate and the
model use distinctness.

**Runs (2026-12-09, tree at `8dacad0`, one heavy job at a time, nothing else
running).** The pinned texts computed on the tree equal the pins the checker
holds (`scripts/btree_local.py --pins`).

| Check | Result |
|---|---|
| `btree_local.py --kani --verus --controls` | pass, complete |
| Kani local steps (split, insert, root link, merge of leaves, steal left and right of leaves) | 6 of 6 pass, every cover satisfied (2/2, 2/2, 1/1, 3/3, 2/2, 2/2); 37 to 184 s each |
| Verus model with `--no-cheating` | 45 verified, 0 errors, 21 s |
| Text controls | 9 of 9 refused |
| Kani mutation controls (part A) | 7 of 7 detected |
| Verus controls (parts B and C) | 11 of 11 detected, including `predicate-ignores-distinct-children` (1 error) and `node-condition-without-distinct-children` (4 errors) |
| `btree_local.py --samples` | `edges` contract proof pass (57 s); 7 of 7 internal-children samples pass with at least one satisfied cover; 425 to 836 s each |
| `bash scripts/verify.sh` (quick) | pass (runner, format, tests, clippy-all, clippy-core) |

The memory figures in the receipts are the running maximum over all child
processes so far (`ru_maxrss` of children), not the peak of each run; the
largest is 11.8 GB, reached by the merge samples. The samples summary reports
`complete: false` because the internal-children forms stay open as before:
the samples are samples, and the 3,388-case campaign is prepared and not run.
Both summaries report `basis: none`, because no row is granted a basis yet.

**The 221-row mapping** (`scripts/btree_rowmap.py`, 53 contracts, every row
mapped, no gaps):

| Status | Rows | What a row still needs |
|---|---:|---|
| candidate | 4 | the confirmed rule text and the per-row checker (`btree_actual_insert` 2, `btree_actual_split` 2) |
| needs-map-word | 121 | item 5: the map words `height` and `len` (owner decision pending) |
| needs-model | 62 | a model theorem for the operation the row states |
| needs-callers | 30 | the maintained callers mapped to a harness or theorem |
| needs-local-step | 4 | a Kani local step on the kernel the row names |

No row has moved. Item 5 waits for the owner; no row is moved until then,
including the tree-only candidates.

#### Coordinator verification of the B-tree merge (claude/i16-btree `e5710a6`, merged as `3273307`)

Runs on the merged tree, one at a time, with nothing else running.

| Check | Result |
| --- | --- |
| rule F machine-code identity, base `35bb20d` (just before the `edges` contract) against the merged tree, release, v0 mangling, seven executables including `btree` and `btree_set` | all seven byte-identical. `codegen_diff`: 691/834/706/645/573/749/833 the same, 0 different |
| `scripts/btree_local.py --kani --verus --controls` | `status: pass`, `complete: true` |
| — Kani local steps | split 137 s, insert 158 s, root-link 15 s, merge of leaves 174 s, left and right steals of leaves 99 s and 97 s. Every cover is satisfied, and peak child RSS is at most 4.5 GB |
| — Verus tree model (`--no-cheating`) | 45 verified, 0 errors |
| — controls | 9 of 9 text controls refused; 18 of 18 solver controls detected (7 Kani product mutations, 11 Verus weakenings, the two distinctness controls among them) |
| `scripts/btree_local.py --samples` | `status: pass`, `complete: false`, because the internal-children forms stay sampled |
| — `edges` contract proof | verified, 48 s |
| — the 7 samples | all verified: merge (0,0,10) 421 s, 3/3 covers; merge (10,10,0) 388 s, 1/3; merge (5,4,5) 384 s, 2/3; steal-left (10,11,0) 568 s, 1/2; steal-left (0,1,10) 700 s, 2/2; steal-right (0,0,11) 718 s, 2/2; steal-right (10,10,1) 645 s, 1/2. Peak child RSS about 11.8 GB (a running maximum) |
| `scripts/test_verify.py` | 125 tests OK |

No row moved: item 5 awaits the owner. Not run on the merged tree:
`verify_btree.py --kani`, `verify_direct_verus.py`, `source_certificate.py`,
Miri, and the 3,388-case campaign.

#### Owner decision of 2026-12-09: B-tree item 5, option (a), map words by model theorem and pinned projection

The B-tree unit found that item 5 as recorded ("built in the existing closure
mechanism") does not fit. `scripts/owner_closure.py` closes an owner by
running each writer from an arbitrary owner under the invariant. A `BTreeMap`
owner is a whole heap tree, which Kani cannot make arbitrary, and
`len == number of pairs` is not a property of words alone. 121 of the 221
stated rows have a map word in their premise.

The owner was given the three options and their trade-offs:

- **(a)** a model theorem plus a pinned projection;
- **(b)** pinned guard texts, which widens rule D, gives no `len`, and covers
  only `height` stores that already have a guard;
- **(c)** leave the 121 rows stated.

The owner's answer, in the owner's words: "A로해봐" (try A).

Recorded as follows:

- **A new disposition.** `scripts/owner_closure.py` gets `model-theorem`, used
  only for the `BTreeMap` owner over `root`, `height` and `len`. A writer site
  takes it only when all of these hold:
  1. Its stored value is a pinned expression, and the whole body of its
     function is pinned.
  2. It is listed with the tree-model function it is read as.
  3. A Verus theorem of the tree model (`--no-cheating`, no `assume` or
     `external_body`) proves the word's condition after that function. The
     conditions are `height < usize::BITS - 1` before a root split,
     `plan_insert`'s refusal at `usize::BITS - 1` projected, and `len` equal
     to the pairs of the model tree.
- **The trust.** This is the reviewed projection of the two B-tree bases,
  extended to the map words. It is not a solver proof of the product.
- **Reporting.** Rows that rely on it take one of the two B-tree bases, never
  another basis. Each such row is printed with "map words by model
  projection". These rows fall under the temporary non-blocking exception of
  2026-12-09.
- **Controls.** Each of the following must be refused:
  - a changed pinned store expression;
  - a changed pinned body;
  - a writer site added without a mapping;
  - a weakened model theorem;
  - a model that drops the height refusal.
  A compile error or a resource failure is not a detection.
- **Rows.** None moves until the per-row checker and these controls are in
  place and the coordinator has verified them. A row that also needs a model
  theorem, caller coverage or a local step still waits for that.

#### Coordinator decision under the owner's rule A: same-named fields of other structs in the B-tree writer scan (2026-12-09)

The writer scan for option (a) matches 33 `BTreeMap` word stores, which are
the writer set of item 5. It also matches 5 stores to fields of other structs
that share a name:

- `InsertPlan.root` at `btree_map.rs:510`;
- `Node.len` in `set_len` at `node.rs:87`;
- the view cursors' own `height` at `view.rs:265`, `view/bplus.rs:245` and
  `view/bplus/partial.rs:1244`.

The unit proposed three options: (i) a mechanical classification; (ii)
narrowing the scanned files, which is unsound; (iii) leaving the sites
uncovered, in which case the owner never closes.

Option (i) adds no new kind of trust. It is a scanner classification that
grants nothing, and it sits inside the owner's option (a). Under rule A ("act
first, then report") the coordinator applied it and reported it to the
owner:

- **`not-owner-word`.**
  - For `self.w`, the enclosing impl's self type `S` is not `BTreeMap`, and
    `S`'s own struct definition has the field `w`, so no auto-deref reaches
    `BTreeMap`.
  - For `node.rs:87`, the whole body and the signature of `set_len` are
    pinned (`node: Link<K, V>`).
  - The classification grants no basis to any row.
- **`plan.root`.** It is a `model-theorem` site of `plan_insert` and
  `commit_insert`, because the value becomes the map root.
- **Controls.** Each of these must be refused:
  - a `BTreeMap` word store added inside such an impl;
  - a changed pinned body or signature;
  - a struct definition that loses the field.

#### Owner decision of 2026-12-09: the hash table proceeds in the local-plus-model direction

The coordinator verified the trial result: three single-slot harnesses with
`mask` free up to `k <= 46`, 5 of 5 product controls detected, and the storage
pairing I3 with 3 controls detected. The owner was asked whether to proceed.
The owner's answer, in the owner's words: "진행" (proceed).

The work, under the existing approvals and with no product change:

1. **Iterator retire step.** Add a `cfg(kani)` child proof module inside
   `src/collections/hash_map/iter.rs` (precedent: the deque `guard_proofs`
   module, decision `711ab1c`). It proves that the per-slot retire step of
   `IntoIter` and `Drain` changes `len` and the slot byte together. A rule F
   machine-code identity check must pass, with the hash-map executables
   included (if no existing executable contains `HashMap` code, the unit
   reports that and proposes one).
2. **Loop model.** A Verus model of the control array at every size for the
   loops listed in the trial (`find`, `find_insert`, `vacant`, `rehash`,
   `Clear::run`, `Scan`, `ExtractIf`, `try_retain`, `resize`, `try_clone`,
   `try_clone_in`, `try_clone_copy`). Part (1) is its one-slot update. The
   model runs with `--no-cheating` and no `assume` or `external_body`.
3. **Projection.** Pin the whole bodies of the product loops and list each
   one with its model function. This is a reviewed projection and is not a
   solver proof.
4. **Pairing at the writers.** Establish I3 at every writer of `ctrl`.
5. **Draft basis and controls.** Draft a basis name that says what the rows
   rely on: actual-Rust Kani with `mask` up to `2^46`, the Verus model, and
   the reviewed projection. Add controls in the manner of the B-tree bases:
   - product mutations detected by Kani;
   - model weakenings refused by Verus;
   - text defects refused by the checker.

The trial's limit, tables of `2^47` or more buckets, is printed with every
row. Rows that rely on the projection block completion under decision 1 of
the fourth set of 2026-11-30. Whether they get a temporary exception like the
B-tree bases is asked when the work is ready. No row moves until the owner
confirms the basis text and the coordinator has verified the work.

#### Item 5 built: the map-word closure, the per-row checker, and the rows that would move (2026-12-09)

This follows the owner's choice of option (a) for item 5 and the
coordinator's `not-owner-word` decision. Both are recorded above. **No row
has moved.** `premise_status.py`, `DISPOSITIONS` and the certificate counting
are unchanged.

**Map-word theorems (Verus, `--no-cheating`).** The tree model
(`tools/direct-verus/btree-tree-model.rs`) now counts the pairs of a tree:

- `pairs(t, h)` counts the pairs of a tree at height `h`.
- `kpairs(s, h, n)` counts the pairs of the first `n` children.
- `map_pairs(root, h)` covers an optional root.

Seven theorems give the map words after each model operation that a pinned
writer is read as:

| Theorem | What it proves |
| --- | --- |
| `empty_map_words` | the empty map |
| `first_pair_words` | the first pair of an empty map |
| `insert_root_words` | one more pair; one more level exactly on a root split |
| `insert_height_below` | the refusal of `plan_insert` keeps the height below `usize::BITS` |
| `shrink_root_words` | `m_shrink_root` keeps the pairs |
| `pillar_words` | a pillar holds no pair |
| `push_root_words` | one more pair for `bulk_push` |

The model verifies 66 items with 0 errors. `scripts/btree_local.py` pins the
model and runs three new Verus controls, each detected:

- `model-drops-the-height-refusal`;
- `map-words-split-keeps-the-moved-pair`;
- `map-words-pillar-holds-a-pair`.

**The closure** is `owner_closure.map_word_report`, run with
`python3 scripts/owner_closure.py --map-words [--controls]`. It is separate
from `report()`: `BTreeMap` is not an entry of `OWNERS` and is never an
instantiated-kani owner.

*How sites are found.* The state_sites inventory gives the field writes and
the `BTreeMap` literals. The state_sites inventory has no kind for a call of
a mutating method on a word, such as `x.root.take()`, so a text scan adds
those calls, placed in their function by the inventory's body rows. A borrow
or pattern of a word name in the B-tree files is refused.

*Sites by disposition (54 in all).*

| Disposition | Sites | Writers |
| --- | ---: | --- |
| `model-theorem` | 28 | `new_in`, `clear`, `shrink_root`, `commit_fit` (callers `try_insert_at` and `VacantEntry::try_insert_with` pinned), `plan_insert` (`plan.root`, as decided), `commit_insert`, `pillar_from_pool`, `bulk_push` (first pair, new root, `len`, the pillar's `root.take()`), the reset of `other` in `try_append`, `into_iter` |
| `not-owner-word` | 5 | `InsertPlan.root` in `InsertPlan::drop` (a method store the scan found), `Node.len` in `set_len` (pinned body and signature), and the `height` of the three view cursors |
| `uncovered` | 21 | `remove_at` (no removal model), `try_split_off` (7 sites, no split_off model), the three clones (9 sites, no clone model), the move in `try_append` (3 sites, no theorem is listed for a move), and the new-root `height` of `bulk_push` (no height bound of packed construction) |

The `not-owner-word` sites grant nothing. The closure is **not closed**, so
every row that needs a map word stays stated.

*Controls*, each refused with its named reason:

| Control | Refused as |
| --- | --- |
| changed store expression | site without an entry |
| changed pinned body | pinned body changed |
| unmapped writer | site without an entry |
| unmapped method store | site without an entry |
| weakened theorem | theorem statement changed |
| model drops the height refusal | theorem statement changed |
| word store in a not-owner impl | site without an entry |
| changed pinned signature | pinned signature changed |
| struct loses the field | the self type has no such field |

**The per-row checker** is `scripts/btree_rowcheck.py`. It reports the rows
that would move and moves none. A contract counts only when all of these
hold:

- each kernel has a passing exhaustive local step in a complete receipt;
- the receipt has `status: pass`, carries the current pins, and shows every
  control detected or refused;
- for a sampled kernel, the samples receipt carries the current pins and
  every sample passes;
- every named theorem is in the verified model;
- every product function that calls the row's kernels is a projected body.
  These callers come from a scan of the B-tree sources, not from the mapping;
- the mapping lists nothing as missing and no pin as still needed;
- a map-word row has the map-word closure closed.

Each row is printed with the temporary-exception label and the
instantiation. A sampled row also carries "sampled; campaign not run".

Checker controls (target `btree_actual_split`), each detected:

- a stale receipt;
- a receipt with a missed control;
- a receipt with a failed step;
- no receipt;
- a theorem not in the model;
- the mapping lists a missing piece;
- a map-word row with an open closure;
- a new product caller of the kernel outside the projected bodies.

**Runs (2026-12-09, one heavy job at a time).**

- **`btree_local.py --kani --verus --controls`, first attempt (08:35–09:03).**
  It finished, but its receipt does not count. I redirected its stdout to
  the path the script writes its receipt to, and that overwrote the head of
  the receipt, including the pins. The readable part showed every step
  passing, but it is not used.
- **Rerun (09:03–09:35): pass, complete.**
  - Kani: 6 of 6 local steps pass, every cover satisfied.
  - Verus: 66 verified.
  - Text controls: 9 of 9 refused.
  - Kani and Verus controls: 21 of 21 detected.
- **The samples were not rerun.** Their receipt predates the model change, so
  its pins are stale. The checker therefore counts no sampled row; no
  sampled row would move in any case.

**Rows that would move (not moved).** The checker passes one contract,
`btree_actual_split`: **2 rows**, basis `local-induction@projection`. The
row's caller is `commit_insert` (projected). Its theorems are
`split_refines` and `insert_premises_hold`. The other 219 rows stay stated.

`btree_actual_insert` (2 rows) is held back by its pin still needed:
`search` (the vacant edge index is at most `count`) and
`VacantEntry::try_insert_with` are not among the projected bodies. Every
other contract is held back by a missing model, a missing local step, an
unprojected caller, or the open map-word closure.

**Script tests and the quick profile.**
- `python3 scripts/test_verify.py`: 128 tests, OK.
- `bash scripts/verify.sh` (quick) on the pinned Rust 1.95.0: pass.
- A first quick run used the default 1.97 toolchain by mistake. Its
  `clippy-all` failed on two `question_mark` lints in an untouched file
  (`view/bplus/fixed.rs`). That run was not a run on the pinned toolchain
  and is not counted.

#### Coordinator verification of the B-tree item 5 merge (claude/i16-btree `e1f0ebe`, merged as `2d28aaf`)

No file under `src/` changed since `3273307`, so the identity check of
`c2d0a64` stands. The runs below were made one at a time.

| Check | Result |
| --- | --- |
| `scripts/owner_closure.py --map-words --controls` | exit 0. Verus verified 66, errors 0. Sites: 28 `model-theorem`, 5 `not-owner-word`, 21 `uncovered`. `closed=false`. 9 of 9 controls detected |
| `scripts/btree_local.py --kani --verus --controls` | `pass`, `complete`. Kani 6 of 6, Verus 66 verified and 0 errors, 21 of 21 solver controls detected, 9 text controls refused |
| `scripts/btree_rowcheck.py --controls` | exit 0. Would move: `btree_actual_split`, 2 rows, `local-induction@projection`. 219 rows stay, the map-word rows among them because the closure is open. 8 of 8 controls detected. The campaign has not been run |
| `scripts/test_verify.py` | 128 tests OK |

The `not-owner-word` site `InsertPlan::drop` (`self.root.take()`) was checked:
the self type is `InsertPlan`, and that type's own field is `root`. The
classification is correct.

No row has moved. The 21 uncovered sites need model theorems that are not
built yet:

- removal (`remove_at`);
- `try_split_off`;
- the three clones;
- the `try_append` move;
- the root height of `bulk_push`.

These theorems, together with the 62 rows that need models, the 30 that need
callers and the 4 that need local steps, continue under the owner's option (a).

#### Hash table, local-plus-model step 1: the iterator retire step (owner decision `be2bd7f`, 2026-12-09)

**Where.** The harnesses are in `iter::scan_proofs::retire`
(`src/collections/hash_map/scan_proofs.rs`). `scan_proofs` is already
declared in `src/collections/hash_map/iter.rs` as a `#[cfg(kani)]` child
module (the precedent of the deque `guard_proofs`, decision `711ab1c`), so no
new declaration was needed. The nested module reads the private `table` and
`scan` fields of `IntoIter` and `Drain`. No product file changes.

**The table.** It has `2^k` buckets and uses the layout `RawTable::allocate`
admits (`raw::checked_layout` and its offset), with no `EMPTY` fill:
- one full slot `index` in group 0, written by the product `set_control`;
- the other 15 bytes of group 0 are `EMPTY`;
- every other control byte is arbitrary;
- `len` is an arbitrary positive word.

The pair `(u8, D)` needs drop, so the retire branch runs.

**What is checked.**

- `IntoIter::next` and `Drain::next`: `table.len` and `scan.remaining` drop
  by one; the slot byte and its mirror become `EMPTY`; any other control byte
  (a free index) is unchanged.
- `IntoIter::fold` with `len == 1`: inside the callback, before the item is
  used, the slot and its mirror are `EMPTY`. `table.len` cannot be observed:
  `fold` consumes the iterator and drops it at its end.

**Loop bounds.** Group 0 holds the visited slot, so `Scan::fill_group` exits
after one pass. With the global unwind of 17 it was unrolled 17 times, each
time with `group::vacant`'s 16-byte loop (Kani builds the portable loop):

- `IntoIter::next` ran 30 min and ran out of memory at the 11 GiB cap;
- a first rebuild of the table still ran out of memory at k < 8 and at k < 4;
- the `fold` harness ran 20 min (4.67 M program steps) and ran out of memory.

Fix: CBMC `--unwindset` bounds of 2 on each outer loop that needs one pass:
`fill_group`; for `fold`, also `fold_indices`' two loops and `Clear::run`'s
three loops (the table drop at the end; after the retire the group is all
`EMPTY`). CBMC's unwinding assertions stay on, so a loop that needed a
second pass would fail the check. The bounds are in
`scripts/hash_slot_trial.py`. Passing several loops as one comma-joined
`--unwindset` did not apply the bounds; one `--unwindset` per loop does.

| Harness | k | Result | Time (incl. build) | Peak RSS | Cover k ≥ 40 |
| --- | --- | --- | --- | --- | --- |
| `retire_into_iter_next_changes_len_and_slot_together` | 2–46 | pass | 35.1 s | 1.5 GiB | satisfied |
| `retire_drain_next_changes_len_and_slot_together` | 2–46 | pass | 38.8 s | 1.5 GiB | satisfied |
| `retire_into_iter_fold_changes_len_and_slot_together` | 2–4 | pass | 145.2 s | 9.8 GiB | unsatisfiable (k ≤ 4) |

Controls are applied in place to `iter.rs` and restored, with the file's
SHA-256 checked after each. The loop IDs name this crate build, so a scratch
copy at another path would not get the bounds. All three were detected:

| Control | Defect | Result |
| --- | --- | --- |
| `into-iter-next-len-kept` | `IntoIter::next` keeps `len` (line 221) | detected |
| `drain-next-byte-kept` | `Drain::next` keeps the slot byte (line 382) | detected |
| `into-iter-fold-byte-kept` | `IntoIter::fold` keeps the slot byte (line 234) | detected |

Not covered: `Drain::fold` (it has the same two statements as
`IntoIter::fold`); `fold` for k > 4 and `table.len` in `fold`; tables of
`2^47` or more buckets.

**Rule F (2).** The baseline is this tree with `proofs.rs` and
`scan_proofs.rs` taken back to `24cfbb4`, isolating this unit's `cfg(kani)`
changes. Both trees were built in the same directory with
`RUSTFLAGS="-C symbol-mangling-version=v0"`, toolchain 1.95.0, and `cargo
build --release --locked --offline --features hash-map,hash-set` of
`tools/throughput-analysis` (15 executables). `cmp`: all 15 are
byte-identical, including `hash_map` and `hash_set`, which contain `HashMap`
code (160 and 139 `jzap::collections::hash_map` symbols). `codegen_diff.py`
on those two: 800 and 835 bodies, 0 different. The offline build needed the
locked optional dependency `brie-tree` in the local cache (`cargo fetch
--locked`).

#### Hash table, local-plus-model step 2: the Verus loop model (2026-12-09)

`tools/direct-verus/hash-table-model.rs` is a standalone Verus crate, checked
with `--no-cheating`. The runner `scripts/hash_local.py` checks that the code
(comments stripped) has no `assume`, `admit`, `external_body`, external
specification or `#[verifier::external...]`, and then runs Verus. No product
file changes.

**State and invariant.** The control array is `c: Seq<u8>` of
`buckets + 16` bytes, with `buckets` a power of two (bit form) from 4 up to
`usize::MAX / 2`. The invariant `layout` says:

- every byte is full, `EMPTY` or `DELETED`;
- each slot's mirror equals the slot;
- a small table's bytes from `buckets` to 16 are `EMPTY` padding.

The invariant `counted` says `len` is the number of full slots and
`growth = capacity_for(mask) − len − tombstones`. `empty_table_exists`
shows that a table of all `EMPTY` bytes satisfies `layout` and `counted`, so
the invariant is not vacuous.

**One-slot update.** `set_slot` writes a slot and its mirror:

- `set_slot_counts`: the counts change by the class of the old and the new
  byte;
- `insert_keeps_table`, `erase_keeps_table` and `retire_keeps_len`: the deltas
  that the trial and step 1 Kani harnesses check on the product writers.

**Loop functions.** Each follows the product's control flow. Callback
results (`equal`, `hash`, predicates, an unwind) come from arbitrary oracle
sequences.

| Model function | Product | Proved, at every size |
| --- | --- | --- |
| `read_group`, `read_vacant`, `first`, `clear` | `group::matching` / `vacant` / `any_empty` / `first_vacant`, `first`, `clear_first` (portable form) | lanes exactly the bytes of the class; lowest lane; one lane cleared |
| `fill_group`, `take_cached`, `scan_next`, `fold_indices` | `Scan` | each full slot visited once, increasing; `remaining` exact; the `remaining = 0; return false` branch unreachable when `remaining > 0` |
| `set_control`, `clear_run` | `set_control`, `Clear::run` (both `pending` values) | without `pending`: every full slot retired once, then all bytes `EMPTY`, `len = 0`, `growth = capacity`. With `pending`: every `DELETED` slot retired, valid table. Any group-aligned start: covers a run resumed after an unwind |
| `find`, `find_insert`, `vacant` (with `wrap_lane`, `probe_next`, `groups`) | the probe loops | a returned slot is below the buckets and holds the tag (occupied) or a vacant byte. Termination is by the group count or the stride bound. The `first_vacant` fallback is reachable only in tables of 4 or 8 buckets |
| `try_retain`, `extract_if_next`, `retire_next`, `retire_fold` (with `write_keeps_frontier`) | `HashMap::try_retain`, `ExtractIf::try_next`, `IntoIter`/`Drain` `next` and `fold` | erasing or retiring the visited slot keeps the scan frontier and the table; every pair visited once |
| `try_clone`, `try_clone_copy`, `try_clone_in`, `insert_one` | `HashMap::try_clone`, `RawTable::try_clone_copy`, `HashMap::try_clone_in` (scan, then the raw insert step) | the copy is a valid table with the source counts; `try_clone_in` visits `len` pairs and keeps the result valid |
| `resize` | `HashMap::resize` | every pair placed by `vacant` in a fresh table; the result holds `len` pairs with `growth = capacity − len`, or an error |
| `rehash` | `RawTable::rehash` | `len` = full + pending throughout; the swap loop terminates (pending count drops); the end has no tombstones and `growth = capacity − len`; the `vacant` failure and an unwinding `hash` exit through `clear_run` with `pending` |

`insert_one` returns "not placed" where the product's `try_insert` would
first grow the table; the growth itself is `resize`.

Result: 122 verified, 0 errors in 4 s.

**Model controls** (`hash_local.py --controls`). Ten weakenings, each refused
by Verus with a verification error and no compile error:

- `mirror-one-past`;
- `erase-growth-on-tombstone` and `insert-growth-kept`;
- `scan-half-group` and `clear-len-kept`;
- `probe-index-unmasked` and `vacant-without-byte-check`;
- `rehash-move-on-tombstone`;
- `layout-without-padding`;
- `retain-growth-on-tombstone`.

Found while building the model:
- My first `layout` constrained bytes past the end of a small table's array.
  It was corrected before any result was recorded.
- `usize::MAX` is not fixed in Verus, so the size bound is
  `buckets <= usize::MAX / 2` rather than a 64-bit constant.

#### Hash table, local-plus-model step 3: the pinned projection (2026-12-09)

`scripts/hash_local.py`, `PROJECTION` and `PINS`. There are 34 product
bodies, each located by a unique anchor (its `impl` header or its own
signature) followed by the first function with the given signature. Each body
is pinned whole: comments and whitespace removed, then hashed with SHA-256.
Each row is listed with its model function(s) in
`tools/direct-verus/hash-table-model.rs`:

- `raw.rs`: `set_control`, `groups`, `find`, `find_insert`, `vacant`,
  `insert_at`, `erase`, `clear`, `rehash`, `try_clone_copy`, `Clear::run`;
- `geometry.rs`: `mirror`, `probe_next`;
- `group.rs`: `matching`, `vacant`, `any_empty`, `first_vacant`,
  `Vacancy::load`, `first`, `clear_first`;
- `iter.rs`: `Scan::new`, `fill_group`, `take_cached`, `next`,
  `fold_indices`; `IntoIter` and `Drain` `next` and `fold`;
  `ExtractIf::try_next`;
- `hash_map.rs`: `try_retain`, `resize`, `try_clone`, `try_clone_in`.

`check_projection` refuses three things:

- a changed body;
- a row naming a model function that does not exist;
- a model loop function (`MODEL_LOOPS`) that no pinned body maps to.

This is a reviewed projection: the match between a product body and its model
function is checked by review of the pinned text, not by a solver. Under
decision 1 of the fourth set of 2026-11-30, rows that rely on it block
completion unless the owner decides otherwise. The group functions are
modelled in their portable form, which Kani builds. The x86-64 SSE2 and
AArch64 NEON forms are the same functions, related to the portable form by
the existing Kani group harness and the NEON trust items.

Text controls (`--controls`), all refused:

| Control | Change | Refused because |
| --- | --- | --- |
| `scan-half-group` | `Scan::fill_group` steps by 8 | pinned product body changed |
| `find-insert-stride-bound` | `find_insert` stride bound `mask + 16` | pinned product body changed |
| `clear-run-len-kept` | `Clear::run` keeps `len` in the group loop | pinned product body changed |
| `model-function-renamed` | `fill_group` renamed in the model | projection names a missing model function |

#### Hash table, local-plus-model step 4: I3 at every writer of `ctrl` (2026-12-09)

**Solver part.** These are in `tools/memory-proof/hash-map.verus.rs`,
composed with the product crate, and run by `verify_hash_map.py`:

- `hash_allocate_pairing_caller` calls the product
  `geometry::checked_sizes`. It proves that a table built as `allocate` and
  `try_clone_copy` build it is a live `paired_table`, and so a `hash_table`
  (through `paired_table_valid`). "Built" means: `ctrl = start + offset`, on
  an allocation of the admitted layout (`table_allocation`, the allocator
  item); `buckets + 16` control bytes; `buckets` slots ending at `ctrl`. The
  pair-layout facts (power-of-two alignment dividing the size) are compiler
  facts, as in `paired_storage`.
- `hash_empty_pairing`: the `empty` literal's `ctrl`
  (`NonNull::<u8>::dangling()`, address 1, core semantics) is the empty case
  of `paired_table`.

The composed hash model gives 496 verified, 0 errors. Solver controls
(`SOLVER_CONTROLS`), both refused with one error:

- `writer_ctrl_past_offset`: the built `ctrl` is one group past `offset`;
- `writer_without_allocator_item`: the allocator item is dropped.

**Scanner part** (`scripts/hash_local.py`, `check_writers`). It reads the
product text of the hash files with `cfg(test)` items and the `cfg(kani)`
proof files removed, and checks three things:

- no field assignment to `ctrl` or `mask`;
- exactly three `RawTable` literals, those of the pinned bodies of `empty`,
  `allocate` and `try_clone_copy` (`WRITER_PINS`), each naming its model
  function;
- the set of whole-table value moves equals the pinned `WRITER_MOVES`. The
  moves are the `table:` and `.table =` sources (`RawTable::empty()`,
  `RawTable::allocate(...)`, `try_clone_copy`), `mem::replace` with
  `RawTable::empty()` (map drop, `into_iter`, `Drain::new`), `mem::swap` in
  `resize` and in `Restore`, and the `Clear` guard's borrows. A move carries
  a whole `RawTable` value with its own pairing.

Text controls, all refused for the intended reason:

| Control | Change | Refused because |
| --- | --- | --- |
| `ctrl-field-write` | `self.table.ctrl = NonNull::dangling()` in the unpinned `try_shrink_to` | field writer of `ctrl` or `mask` |
| `allocate-offset-changed` | `allocate` places `ctrl` at `offset + 16` | pinned writer body changed |
| `extra-table-move` | a `mem::replace` of the table in `try_shrink_to` | whole-table moves changed |

Trusted, as in rule B: the allocator item (a live allocation of the
requested layout is nonnull, aligned and within the address space), the pair
layout compiler facts, and the dangling address of `NonNull<u8>`.

#### Hash table, local-plus-model step 5: draft basis text and controls (2026-12-09)

A draft for the owner. No basis is granted, no row moves, and nothing is
wired into `premise_status.py` or the certificate.

**Draft name.** `model-projection@kani-k46`. It follows the B-tree bases
`model-projection@sampled-kani` and `local-induction@projection` and says
what a row relies on:

- actual-Rust Kani on the product's single-slot writers and iterator retire
  step, with the bucket exponent free up to k ≤ 46;
- the Verus model of the control array and the table loops at every size;
- the reviewed projection that pins the product loop bodies to the model.

**Draft rule text.** A hash-table row takes the basis only while all of the
following hold:

1. **Kani (step 1 and the trial).** The single-slot writers (`set_control`,
   `insert_at`, `erase`) and the iterator retire step (`IntoIter` and `Drain`
   `next`, `IntoIter::fold`) pass their harnesses. Each harness checks that
   `len`, `growth` and the slot byte change together and that no other byte
   changes. The free exponent goes up to k ≤ 46 (`fold` k ≤ 4). The harnesses
   use the pinned CBMC loop bounds with unwinding assertions on.
2. **Model (step 2).** `tools/direct-verus/hash-table-model.rs` verifies
   with `--no-cheating`, with no `assume`, `admit` or `external_body` in its
   code. Its one-slot lemmas state the same deltas as the Kani harnesses.
3. **Projection (step 3).** Every product loop body in `PROJECTION` has its
   pinned hash, every listed model function exists, and every model loop
   function is mapped.
4. **Storage pairing (step 4).** `paired_table` and `paired_table_valid`
   verify in the composed hash model. The writers of `ctrl` are exactly the
   pinned literals and moves, and their pairing callers verify.
5. **Controls.** Every control below is detected or refused.

**Label printed with every row.** "relies on a reviewed projection; Kani
covers tables of at most 2^46 buckets, not 2^47 or more; model at every size".
Under decision 1 of the fourth set of 2026-11-30, these rows block completion
unless the owner decides otherwise. Whether they get a temporary exception
like the B-tree bases is the owner's question when the work is confirmed.

**Trusted** (each item of the fixed list):

- the allocator item and the pair-layout compiler facts (rule B and I3);
- the dangling address of `NonNull<u8>` (core semantics);
- the SIMD forms of the group functions, related to the portable form by the
  Kani group harness and the NEON trust items;
- the review of the projection.

**Controls**, in the manner of the B-tree bases:

| Kind | Where | Count | Result |
| --- | --- | ---: | --- |
| product mutations detected by Kani | `hash_slot_trial.py --controls`: 5 trial (`raw.rs` writers) and 3 retire (`iter.rs`, in place and restored) | 8 | all detected |
| model weakenings refused by Verus | `hash_local.py --controls`: 10 on the loop model; `verify_hash_map.py --mutations`: 3 `paired_table` and 2 writer-pairing | 15 | all refused |
| text defects refused by the checker | `hash_local.py --controls`: 3 pinned loop bodies, 1 model rename, 1 `ctrl` field write, 1 writer body, 1 table move | 7 | all refused |

**Not done:**

- the mapping of the hash rows (the 104 stated rows of this unit) to the
  model functions they rely on;
- any certificate wiring;
- the owner's confirmation of the name, the text and the blocking question.

Final checks for steps 1–5 (run one at a time, `RUSTUP_TOOLCHAIN=1.95.0`;
the only product-file changes are in the `cfg(kani)` files `proofs.rs` and
`scan_proofs.rs`):

| Check | Result | Time |
| --- | --- | ---: |
| `python3 scripts/hash_local.py --verus --controls` | model 122 verified, 0 errors; 10/10 model controls; 7/7 text controls; 34 pinned bodies; writers: 3 literals, 11 moves | 47 s |
| `python3 scripts/hash_slot_trial.py --controls` | 6/6 harnesses pass (peak RSS 0.6 GiB, 1.5 GiB, 9.7 GiB for `fold`); 8/8 product controls detected; `src` restored | 624 s |
| `python3 scripts/verify_hash_map.py --kani --mutations` | pass, `complete=True`; Kani 7/7; 63 controls detected | 1513 s |
| `python3 -m unittest test_verify` | 125 OK | 391 s |
| `bash scripts/verify.sh` (quick) | PASS | 437 s |
| rule F (2), step 1 | 15 executables byte-identical, `hash_map` and `hash_set` included | — |

Not run: `scripts/source_certificate.py` (nothing is wired), Miri, the link
profiles, the Kani trial under `--object-bits 12`.

#### Coordinator verification of the hash local-plus-model merge (claude/i16-hash `710d2f0`, merged as `48de302`)

Runs on the merged tree, one at a time.

| Check | Result |
| --- | --- |
| rule F machine-code identity, base `8208094` against the merged tree, release, v0 mangling, `--features hash-map,hash-set`; executables `hash_map`, `hash_set`, `deque`, `string` | all four byte-identical. `codegen_diff`: 800/835/691/706 functions the same, 0 different. Under `src/`, only the `cfg(kani)` file `scan_proofs.rs` changed |
| `scripts/hash_local.py --verus --controls` | exit 0. Model weakenings detected, and the text and scanner controls refused, each with its named reason |
| `scripts/hash_slot_trial.py --controls` | 6 of 6 harnesses pass, 8 of 8 product controls detected. `set_control`, `insert_at` and `erase` in 23 s to 50 s. `IntoIter::next` and `Drain::next` in 38 s, 1.5 GiB each. `IntoIter::fold` in 122 s, 9.7 GiB, close to the 11 GiB cap |
| `scripts/verify_hash_map.py --kani --mutations` | `complete=True` |
| `scripts/test_verify.py` | 128 tests OK |

The coordinator checked the loop bounds. The trial passes `--unwindset <loop>:2`
for each listed loop, with one flag per loop, and does not pass
`--no-unwinding-checks`. Kani's unwinding assertions therefore stay on, and a
reachable third pass of a bounded loop would fail the harness.

Limits printed with the result:
- `IntoIter::fold` is proved only for tables of at most 2^4 buckets. It checks
  that the bytes are `EMPTY` before the callback, but not `len`, which cannot
  be observed after `fold`.
- `Drain::fold` is not covered.
- The other single-slot harnesses cover `k <= 46`.
- The 104 hash rows are not yet mapped to model functions. Nothing is wired
  into the certificate, and no row has moved.

#### Owner decision of 2026-12-09: the hash basis `model-projection@kani-k46`, closed as a follow-up and not as completion

The owner was given the three parts of the hash evidence:

1. actual-Rust Kani on the single-slot writers, for tables of at most `2^46`
   buckets;
2. a Verus model of the whole-table loops at every size;
3. a reviewed projection from the model to the product loops.

The owner was then asked whether these rows block completion, which decision
1 of the fourth set of 2026-11-30 says they do, or take a temporary exception
like the B-tree bases. The owner's answer, in the owner's words: "완료는 아님
후속 과제로 하고 일단은 닫아" (not completion; make it a follow-up task, and
close it for now).

Recorded as follows. If the owner meant otherwise, this subsection is to be
corrected.

- **Basis.** The name is `model-projection@kani-k46`. It is reported under its
  own name and count and is never merged into another basis. Each row is
  printed with "relies on a reviewed projection; Kani covers tables of at most
  2^46 buckets, not 2^47 or more; the model covers every size".
- **Closed.** A row that the hash row checker grants leaves
  `premise-stated-not-proved` and takes this basis.
- **Not completion.** These rows still block completion, under decision 1 of
  the fourth set, which is unchanged. Unlike the B-tree bases, they get no
  non-blocking exception. The certificate lists them in a separate
  "follow-up" group: the reviewed projection is to be replaced by a proof.
  The count of this group is never added to a proved or completed count.
- **Limits.** A row that relies on `IntoIter::fold` for tables of more than
  `2^4` buckets, or on `Drain::fold`, does not take the basis. It stays stated
  until those are covered.
- **Rows.** A row moves only through the hash row checker, with its controls
  detected and with the coordinator's verification.

#### Wiring of `model-projection@kani-k46` (after owner decision `d2be10c`), unverified draft

- `scripts/hash_rowcheck.py` uses the label of `d2be10c` word for word. A row
  in `IntoIter::fold` or `Drain::fold` of `src/collections/hash_map/iter.rs`
  stays stated (`LIMITED`), and the control `fold-limit-dropped` checks that the
  limit is applied. `run` gives one token per granted row (contract, file,
  owner, function), only when all six row-checker controls are detected.
- `scripts/premise_status.py`: `HASH_FOLLOWUP` is a disposition, not a named
  basis. `FOLLOW_UP = (HASH_FOLLOWUP,)` and
  `BLOCKING = FOLLOW_UP + (premise-stated-not-proved, unproved)`.
  `disposition` grants the basis only to a row whose token is verified.
- `scripts/source_certificate.py`: the `hash-map` stage also runs
  `hash_local.py --verus --controls` and `hash_slot_trial.py --controls`. The
  row checker reads those receipts from the same run. Follow-up rows are added
  to `open_source`, so they block completion. They are listed in a separate
  `follow_up` group with the label and are never counted as proved or
  completed.
- Test: `test_hash_followup_rows_block_completion`.
- Current result on this source: 104 stated hash rows. 51 would take the basis,
  in 23 (contract, function) groups. 53 stay. Compared with the earlier count of
  53, the 4 fold rows of `hash_retire_caller` now stay under the limit, and 2
  rows were added by the `Drain::fold` harness. No row counts until the
  coordinator has verified it.

#### Coordinator verification of the hash follow-up wiring (claude/i16-hash `998a5cb`, merged as `ef31a42`)

Runs on the merged tree, one at a time.

| Check | Result |
| --- | --- |
| rule F identity, base `02cc31c`, `--features hash-map,hash-set` (`hash_map`, `hash_set`, `deque`, `string`) | 800/835/691/706 functions the same, 0 different |
| `scripts/hash_local.py --verus --controls` | exit 0 |
| `scripts/hash_slot_trial.py --controls` | 7 of 7 harnesses pass, `Drain::fold` at `k <= 4` among them; 9 of 9 product controls detected |
| `scripts/verify_hash_map.py --kani --mutations` | `complete=True` |
| `scripts/hash_rowcheck.py --controls` | 104 stated hash rows: 51 granted, 53 stay; 6 of 6 controls detected (a failed Kani harness, a missed model control, an unpinned body, a missing model function, a failed I3 receipt, the fold limit dropped) |
| `scripts/test_verify.py` | 129 tests OK |
| recount on the same inputs as the certificate, with the hash row-checker tokens | `model-projection@kani-k46`: **51**; `premise-stated-not-proved`: 576 → **525** |

The 51 rows are in the blocking follow-up group. They are not a proved or
completed count; under the owner decision `d2be10c` they still block
completion.

The 53 rows that stay, by first reason:
- 13 auto-trait rows (the hash types have no owner closure);
- 4 fold rows (the owner's limit);
- 3 `get_disjoint_mut` duplicate-index rows;
- 3 `replace_key` rows;
- 2 `buckets_for` rows;
- the rest are rows in functions whose bodies are not yet pinned: the
  `HashMap` lookups, the `Entry` methods, `Iter`/`IterMut`, and the
  `RawTable` accessors and drops.

Not run on the merged tree: the full `source_certificate.py`, Miri, the link
profiles.

#### Hash table, step 6: the callers of the accessors (coordinator request after `652578e`), unverified draft

No product file changed. The changes are the model, the pins and the
scanners. No new trust item was added.

- **Model** (`tools/direct-verus/hash-table-model.rs`, `--no-cheating`, 157
  verified). Each new function is the image of pinned product bodies, and its
  `ensures` is the `requires` of the contract its rows are bound to:
  - `lookup` (`HashMap::find` and its users): a found index is a full slot
    below the buckets, with `len >= 1` and `len + growth <= mask`.
  - `occupied` (`find_insert` as used by `try_insert` and `try_replace_key`).
  - `iter_next` and `iter_fold` (`Iter`/`IterMut`, read only).
  - `disjoint_check` (the duplicate loop of `try_get_disjoint_mut`).
  - `buckets_for` (zero, or a power of two of at least four whose capacity
    covers the request; the doubling loop models
    `checked_next_power_of_two`).
  - `reserve_one` (`try_reserve(1)` from a table with no credit). A rehash or
    a resize leaves `growth >= 1`, and the early return of `resize` is not
    taken. A bucket count above `usize::MAX / 2` is modelled as failure,
    because `checked_sizes` refuses it (`hash_allocate_caller` ensures
    `controls == buckets + 16 <= isize::MAX`).
  - `prepare_insert_at` (meets `hash_insert_at_caller`) and
    `insert_vacant_at` (the slot is full after).
  - `allocated_shape` (a live allocated table has a live shape).
  - The `resize` `ensures` also gained `growth == capacity_for - len`, which
    its body already returned.
- **Pins** (`scripts/hash_local.py`, `PROJECTION`): 39 more bodies, 73 in
  all.
  - `hash_map.rs`: `find`, `get`, `get_key_value`, `get_mut`, `remove_entry`,
    `try_get_disjoint_mut`, `get_disjoint_unchecked_mut`, `try_replace_key`,
    `try_reserve`, `try_shrink_to`, `try_with_capacity_and_hasher_in`,
    `prepare_insert(_at)`, `insert_vacant(_at)`, `try_insert`, `entry`, and
    `Drop for HashMap`.
  - The `OccupiedEntry` methods, plus `VacantEntry::try_insert_entry` and
    `initialize`.
  - `Iter`/`IterMut` `next`/`fold`, and `Drop for IntoIter`.
  - `buckets_for`, `allocation`, `slot`, `replace_key`, `control`, and the
    drops of `Free`, `Owner` and `Storage`.
- **Caller scanner** (`check_callers`). In the product text, with tests and
  comments removed, every call of these lies inside a pinned body:
  - the accessors `slot`, `control`, `erase`, `insert_at`, `replace_key`,
    `allocation`;
  - `RawTable::allocate`, `resize`, `prepare_insert(_at)`,
    `insert_vacant(_at)`;
  - the direct slot pointer `cast::<(K,V)>().sub(`;
  - the literals `Free{`, `Owner{`, `Storage{`, `OccupiedEntry{`.

  `OccupiedEntry::index` has no writer.
- **Controls**:
  - model controls (Verus error): `prepare-without-credit-check`,
    `buckets-for-half-round`, `disjoint-skip-last`, `reserve-keeps-full-table`;
  - text controls (refused): `slot-call-outside`, `get-without-find`,
    `entry-index-written`, `model-lookup-renamed`;
  - row-checker control: `caller-check-missing`.
- **Existing controls moved**: the step-4 text controls `ctrl-field-write`
  and `extra-table-move` now insert into `try_shrink_to_fit`, because
  `try_shrink_to` is now pinned. They are still refused for their own reasons.
- **Rows that stay**:
  - the 13 auto-trait rows;
  - the 4 fold rows (owner decision `d2be10c`);
  - the 2 `get_disjoint_unchecked_mut` rows, whose distinct-slot premise is
    the promise of the caller of a public unsafe fn. That is not covered here.
- **Note on `replace_key`**: the rows take the memory facts only. The index
  is a full slot, and the key field is the only thing written. That the new
  key keeps the hash and equality class is the `HashSet` caller's `Eq`/`Hash`
  contract, as before.

Results of step 6. All runs are on this source, one job at a time. The
container had restarted, so Verus `0.2026.11.02.8bf68ee` was reinstalled from
its release archive, and Rust 1.95.0 was used.

| Check | Result |
| --- | --- |
| `hash_local.py --verus --controls` | exit 0; 157 verified; 14 of 14 model controls and 11 of 11 text controls detected; caller check passes |
| `hash_slot_trial.py --controls` | 7 of 7 harnesses pass, 9 of 9 controls detected |
| `verify_hash_map.py --kani --mutations` | `complete=True` |
| `hash_rowcheck.py --controls` | 104 stated hash rows: 85 would take the basis, 19 stay; 7 of 7 controls detected |
| `test_verify.py` | 129 tests; the one failure (this unit's own test fixture lacked the `callers` key) was fixed and the test reruns OK |
| `verify.sh` quick | PASS |

#### Coordinator verification of Hash step 6 (merge `3e06164`, 2026-12-09)

The coordinator merged `65792fb` into `3e06164` and reran each check on that
tree, one job at a time. No product file changed in the merge. Kani 0.68,
Verus `0.2026.11.02`, Rust 1.95.0. Not run: the full `source_certificate.py`,
Miri, Loom and the link profiles.

| Check | Result | Time |
| --- | --- | ---: |
| `hash_local.py --verus --controls` | exit 0; 157 verified, 0 errors; 14 of 14 model controls and 11 of 11 text controls detected; the receipt has the `callers` key (15 call groups) | 90 s |
| `hash_slot_trial.py --controls` | exit 0; 7 of 7 harnesses pass; 9 of 9 controls detected | 827 s |
| `verify_hash_map.py --kani --mutations` | exit 0; status `pass`, `complete=True`, source unchanged; Kani 7 of 7; 63 controls | 1450 s |
| `hash_rowcheck.py --controls` | exit 0; 104 stated hash rows: 85 would take the basis, 19 stay (13 auto-trait, 4 fold per `d2be10c`, 2 `get_disjoint_unchecked_mut`); 7 of 7 controls detected | |
| `test_verify.py` | 129 tests, OK | 373 s |
| `verify.sh` quick | PASS | |

Review notes:

- The three `replace_key` rows bind the Kani contract
  `hash_set_replace_preserves_slot_class_length_and_credit`, whose stated
  premise is a FULL index supplied by the occupied search. The `occupied`
  model function gives exactly that. The hash and equality class of the new
  key is not claimed; it stays the `HashSet` caller's `Eq`/`Hash` contract.
- The two `get_disjoint_unchecked_mut` rows stay. No trust item was added for
  them.

Recount on this tree: `model-projection@kani-k46` 51 → 85; stated
525 → 491. The 34 newly granted rows are hash rows; the hash area now has 19
stated rows. The basis keeps its status as a blocking follow-up group
(`d2be10c`).

#### Owner decision: a hash-only trust-row check for `get_disjoint_unchecked_mut` (2026-12-09)

The coordinator's earlier task (bind the two rows "exactly as the precedents
do") was wrong. The Hash session stopped before any change and reported that
the existing mechanism refuses these rows. The coordinator confirmed both
refusals on the tree:

- `check_trusted_rows` refuses a trust-boundary row of a contract outside the
  four credit contracts (`scripts/premise_status.py:1053`; approved list of
  2026-12-02 above). Both rows bind `hash_physical_duplicates`.
- `safety_docs` asserts that `TRUST_DOCS` equals the set of documents used by
  the charge-closure trust sites (`scripts/charge_closure.py:1143`).

Also, unlike the precedents, this body does more than store the caller's
words: it calls `find` and builds references.

The owner chose option 1 of three (1: a separate hash-only check; 2: relax
the existing refusal; 3: leave the rows stated):

- A separate check, used only for
  `('src/collections/hash_map.rs', 'HashMap', 'get_disjoint_unchecked_mut')`.
  The existing `TRUST_BOUNDARY_ROWS`, `check_trusted_rows`, `TRUST_DOCS` and
  `safety_docs` keep their meaning and refusals unchanged.
- The item is the existing fixed item `public-unsafe-caller`. No new trust
  item.
- The premise taken on trust is only the distinct-slot premise. The `# Safety`
  section must state "Every found value must occupy a distinct physical
  slot." The function must be a `pub unsafe fn` with its pinned body text.
  The product text must contain no library call of the function.
- Controls that must be refused: a library call of the function; a `# Safety`
  section without the distinct-slot sentence; a changed body; the check
  applied to any other function or row.
- No product change.

#### Hash-only trust-row check of `get_disjoint_unchecked_mut` (owner decision `5957efd`), unverified draft

`scripts/hash_trust_row.py` implements option 1. It applies to one row key
only: `('src/collections/hash_map.rs', 'HashMap',
'get_disjoint_unchecked_mut')`, with contract `hash_physical_duplicates` and
the fixed item `public-unsafe-caller`. `TRUST_BOUNDARY_ROWS`,
`check_trusted_rows`, `TRUST_DOCS` and `safety_docs` are unchanged, and the
test checks that the key is in neither table.

`check` refuses unless all of these hold:
- the `# Safety` section of the one `pub unsafe fn` states "Every found value
  must occupy a distinct physical slot.";
- the whole body (comments and whitespace removed) has its pinned SHA-256;
- the identifier `get_disjoint_unchecked_mut` appears in `src/` only in its
  single definition, whatever follows it (a call, or the function used as a
  value). Test items and comments are removed; proof files are scanned too.
  This was tightened after the coordinator's review of `d9c32cb`: a use of
  the function as a value was not refused before.

`run` returns the token only when `check` passes and every control is
refused. `premise_status.disposition` calls `hash_trust_row` after
`trust_row`, and the certificate adds the token and reports the run under
`hash_trust_row`. In `hash_rowcheck.py` the rows stay out of
`model-projection@kani-k46`.

Controls, all refused:
- a library call (in `try_shrink_to_fit`);
- the function used as a value, with a turbofish
  (`Self::get_disjoint_unchecked_mut::<K, 0>`) and without one (an
  `unsafe fn` binding);
- a `# Safety` section without the sentence;
- a changed body (`slot(0)`);
- the basis applied to another function, file or contract.

Results: the 2 rows become `trust-boundary`, so 17 hash rows stay stated
(13 auto-trait, 4 fold). `test_verify` 130 OK; `verify.sh` quick PASS. No
product change. After the fix: 8 of 8 controls refused, `test_verify` 130 OK.

#### Coordinator verification of the hash-only trust-row check (merge `b0d4b16`, 2026-12-09)

The coordinator merged `d9c32cb` (as `4c40036`) and reviewed it. The check
and its six controls reproduced, but the caller scan had a hole: it required
a `(` after the name, so a library use of the function as a value was not
refused. The coordinator inserted two such lines on a copy of `src/` and
neither was refused:

- `let _f = Self::get_disjoint_unchecked_mut::<K, 0>;`
- `let _f: unsafe fn(&mut Self, [&K; 0]) -> _ = Self::get_disjoint_unchecked_mut;`

The session fixed it in `b0d4b16`: any occurrence of the identifier in `src/`
(tests and comments removed) other than the single definition is refused, and
both lines are controls. The merge was a fast-forward to `b0d4b16`. No
product file changed.

Reruns on that tree, one job at a time:

| Check | Result |
| --- | --- |
| `hash_trust_row.py` | exit 0; check passes; token given; 8 of 8 controls refused |
| The coordinator's own extra probes (not in the control list): the name inside `core::ptr::addr_of!(…)` in `hash_map.rs`; a reference through the full path from `hash_set.rs` | both refused |
| `test_verify.py` | 130 tests, OK |
| `verify.sh` quick | PASS |

Recount: `trust-boundary` 31 → 33 (the two `get_disjoint_unchecked_mut` rows
under `public-unsafe-caller`); stated 491 → 489. The hash area has 17 stated
rows: 13 auto-trait and 4 fold. Not run: the full `source_certificate.py`,
Miri, Loom and the link profiles.

#### Owner decision: start the unassigned rows (2026-12-10)

The owner approved starting the rows that no unit session had taken. On
`ef68ded` there are 114 such stated rows. They are split by area among the
three idle sessions:

| Group | Session | Files | Rows | Main contracts |
| --- | --- | --- | ---: | --- |
| A | Vec and Box | `src/init*`, `src/clone.rs`, `src/storage.rs`, `src/capacity.rs` | 54 | `prefix_storage_connection` 30, `reallocation_credit` 6, `allocation_credit` 5, `capacity_bytes` 5, others 8 |
| B | VecDeque | `src/string*`, `src/collections/binary_heap*`, `src/scratch*`, `src/compaction.rs` | 35 | String, BinaryHeap and Scratch Kani contracts 16, caller contracts 19 |
| C | Rc/Arc | `src/budget*` | 25 | `concurrent_commit_preserves_tokens` 12, `shared_typed_transfer` 6, others 7 |

Rules for every group:

- Use only bases the owner has already approved. A new kind of trust, a new
  proof form or a wider scope is a stop-and-report point.
- Before proposing a row, read the earlier records for it in this document
  (several of these rows were considered at earlier steps and left stated,
  for example `capacity_bytes` and `commit_reserved_owner`).
- Proofs must not change product behaviour. A `cfg(kani)`-only product edit
  needs the machine-code identity check.
- Report the rows that would move, by contract and basis, before any row is
  counted. The coordinator reruns every check.

<<<<<<< HEAD
#### Group C (budget), step 1: applied by precedent (2026-12-10)

The Rc/Arc session reported step 1 for the 25 budget rows (no code, no
checks run). Under the precedent rule of 2026-12-08 the coordinator applies:

- **Applied by precedent, question 4 of unit 6** (maintained functions without
  a `requires` that restate the pinned body over arbitrary words): 9 rows.
  - `Accounting::same_domain` (`budget.rs:509`), `Accounting::is_metered`
    (`:521`), `MemoryBudget::limit` (`:60`).
  - `ConcurrentMemoryBudget::limit` (`concurrent.rs:40`),
    `ConcurrentReservation::bytes` (`:117`), `ConcurrentCharge::bytes`
    (`:153`), `ConcurrentBudget::try_clone` (`:241`).
  - `ConcurrentCharge::retain` (`concurrent.rs:156`, `mem::forget(self)`) and
    `AccountingCharge::retain` (`budget.rs:611`). The body changes no ledger
    word. The charge left in the ledger stays the callers' credit-contract
    matter; these rows do not claim it.
- **Applied by precedent, `Accounting::release` of unit 2** (a `cfg_attr`-only
  Verus spec with ghost parameters, under rule F, machine code identical):
  `Accounting::reserve` (`budget.rs:525`) and `AccountingReservation::commit`
  (`:587`), 2 rows. If the spec does not verify, the rows stay stated and the
  session reports.
- **Not applied, kept stated until the owner decides**: 3 rows whose bodies
  exist only outside product builds: the Verus-form `Debug` bodies of
  `LedgerAtomic` (`ledger_atomic.rs:181`) and `LedgerCell`
  (`ledger_cell.rs:128`), and `ConcurrentMemoryBudget::new` under
  `cfg(jzap_loom)` (`concurrent.rs:33`). Question 4 covered product bodies
  only.
- **Stay, as reported**: 11 rows (8 Arc rows by question 3 of unit 6;
  `OwnedBudget::try_new`, `OwnedBudget::reserve` and `OwnedBudget::try_clone`,
  each needing a wider scope or a new rebinding).
=======
## Group B of the unassigned rows: step 1 survey (2026-12-10)

Authority: "Owner decision: start the unassigned rows (2026-12-10)" (commit
`eacfad4`), group B (String, BinaryHeap, Scratch, compaction; 35 stated rows
on `ef68ded`). Step 1 is a survey only: no row is moved, no binding, checker,
harness or product file changed. For each contract the earlier records were
read first (unit 1 design and step E for compaction, unit 7 for the heap,
unit 8 for Scratch, unit 9 and rule E for String, the precedent rule, the
`instantiated-kani+guard` confirmation and the Kani-contract decision of
2026-12-08).

### Candidates on an existing basis (14 rows)

| Rows | Contract today | Proposed basis | Precedent or rule | What step 2 needs |
| --- | --- | --- | --- | --- |
| `scratch.rs:97`, `:99` (`Scratch::pop`) | `scratch_pop_caller` | `instantiated-kani+trust` (rule C, no local fact) | the VecDeque entry callers (unit 4, accepted under the precedent rule): the `is_empty` guard of `pop` is modeled in the maintained caller instead of `0<len` being a conjunct; unit 8 left it only because the fact was a conjunct | restate `scratch_pop_caller` to require `len<=cap` and the two storage conjuncts of rule C and model `if len == 0 { return None }`; a solver control that drops the guard |
| `scratch.rs:30` (`Scratch::new`, `len: Checked::new(0)`) | `kani:` bounded scenario | `no-premise` | `empty_owner`, `deque_empty_owner` | a requires-free caller: length 0 is at most every storage length |
| `scratch.rs:222` (`Rollback.original` in `Scratch::try_extend`), `scratch/owned.rs:180` (`OwnedRollback.original` in `ScratchBuf::try_extend`) | `kani:` bounded scenarios | `no-premise` | unit 6 question 4 (rows that hold for every word): the guard only passes `original` to the safe `truncate` (`Scratch::truncate`, whose caller contract has no premise on the target, and `Vec::truncate`), which accepts every word | a requires-free caller; pin the two `Drop` bodies |
| `scratch.rs:239` (`Scratch::from_bytes`, `slice::from_raw_parts_mut(bytes.as_mut_ptr().cast::<MaybeUninit<u8>>(), bytes.len())`) | `kani:` bounded scenario | `trust-boundary`, item `core-semantics` | unit 6 question 5 (a Rust guarantee about an operand, with the block pinned): the operand is a safe `&mut [u8]` and `MaybeUninit<u8>` has the layout of `u8` | a pinned-row trust contract for this block |
| `binary_heap/iter.rs:27` (`Drain::new`, `core::set_len(&mut heap.data, 0)`) | `kani:` bounded scenario | `no-premise` | as for `Rollback.original`: length 0 is admitted for every Vec state and needs no initialized element | a requires-free caller of the `set_len(.., 0)` call |
| `binary_heap.rs:315` (`PeekMut::deref`), `:326` (`deref_mut`, the root reference) | `heap_peek_caller` | `instantiated-kani+guard` | the confirmed basis; the confirmation says "a guard of another type or file needs its own Kani proof" | a Kani proof of the product `PeekMut` guard (below) and a guard-form restatement of `heap_peek_caller` |
| `binary_heap.rs:323`, `:333`, `:343` (the `set_len` blocks of `deref_mut`, `Drop`, `pop`) | `kani:` bounded scenario | `instantiated-kani+guard` | as above | the same proof; rebind the three rows to the guard callers |
| `binary_heap/core.rs:176`, `:182` (`core::set_len`) | `kani:` bounded scenario | reported with the guard basis, as `copy_ring` | the helper rule of the `Drain` step: a helper discharged only by its callers | every caller accepted: the three `PeekMut` calls and `Drain::new` above |

`PeekMut` needs no product edit: its fields are private to
`collections::binary_heap`, and the proof modules are below it (the existing
harness `closure_peek_mut_restores_the_length` already reads `guard.heap`).
Its reachable states are few: after `peek_mut` (`original_len == None`, the
heap nonempty) and after the first `deref_mut` (`Some(n)`, length 1,
`n <= capacity`); a later `deref_mut` or `deref` changes nothing. A proof from
an arbitrary guard state, as for the deque `Drain`, can be built in the heap
proof files; its product-defect controls would be the existing
`closure-heap-peek-*` mutations.

Whether these 14 rows may use the precedents named is for the coordinator to
confirm; the `PeekMut` rows also need the step 2 proof before they count.

### Rows that stay stated (21), each with its reason

| Rows | Contract | Reason |
| --- | --- | --- |
| `string.rs:85`, `:90`, `convert.rs:188`, `:199`, `:230`, `:243` (6) | `kani:string::proofs::scalar_encoding_fits_four_bytes_and_is_utf8` | the premise is the UTF-8 invariant, which the owner placed out of scope (unit 9, approval of 2026-11-29) |
| `string.rs:175`, `encoding.rs:11` (2) | `string_push_caller` | `len<=cap` is the `Vec<u8>` invariant; the String wrapper is not closed (unit 9; rule E stopped at its first probes and is on hold) |
| `edit.rs:89` (1) | `string_replace_caller` | as above |
| `edit.rs:127`, `:138` (2) | `retain_next` | `width <= original - read` rests on the UTF-8 validity of the unread suffix (out of scope); the cursor words are a `Retain` guard of a String, which is not closed |
| `edit.rs:186` (1) | `retain_restore` | the `Retain` guard state at its drop; the guard basis needs a closed owner and String is not closed |
| `edit.rs:264` (1) | `string_drain_restore` | the String `Drain` guard; same |
| `binary_heap/iter.rs:33`, `:46`, `:58`, `:75` (4) | `span_remaining_caller`, `span_next_caller`, `span_next_back_caller`, `span_clear_caller` | the heap `Drain` guard: its fields are private to `binary_heap::iter`, so a Kani proof from an arbitrary guard state needs a `cfg(kani)` module inside that product file, and the owner's permission for such a module covers only `src/deque/iter.rs` and its `Drain` (decision `711ab1c`). The four contracts are also shared with Vec rows and would need heap-specific guard callers |
| `binary_heap/core.rs:38` (1) | `heap_restore_caller` | `Hole::drop` is drop glue of a guard over a `&mut [T]` slice, not over a closed owner; the guard basis needs a closed owner, and combining it with rule C for the slice is a new form (unit 7 left it for the same reason) |
| `compaction.rs:190`, `:191`, `:203` (3) | `c_keep_live`, `c_remove_live` | the two product callers are now both checked: `compact_one` (`vec::compaction_driver`, direct-source) and `VecDeque::try_retain_mut`, whose maintained caller `deque_retain_caller` (accepted under rule A, body pinned) calls the product `keep_live`/`remove_live` under Verus. But rule A's caller discharge admits only rows in an owner's files (condition 4) and one owner, and these rows are in the shared `src/compaction.rs` with callers of two owners. The unit 1 design (section 5) put this to the owner; it is not decided. Using rule A here would widen its scope |

### Decisions for the owner (from this survey)

1. Confirm the precedents of the first table for the 14 rows, and the step 2
   work they need (four restatements or requires-free callers, one pinned
   trust row, the `PeekMut` Kani proof).
2. Compaction: may `c_keep_live` and `c_remove_live` take rule A's
   verified-caller discharge with rows in `src/compaction.rs`, when one caller
   is direct-source and the other an accepted rule A maintained caller?
   (3 rows.)
3. Heap `Drain`: may a `cfg(kani)`-only module be added inside
   `src/collections/binary_heap/iter.rs`, under the same conditions as the
   deque one (machine code identical, no visibility change outside
   `cfg(kani)`)? (4 rows.)
>>>>>>> 180c525f7d25a3d4f7798e24fee01b81d180444c

#### Group B (String, BinaryHeap, Scratch, compaction), step 1: applied by precedent (2026-12-10)

The VecDeque session reported step 1 for the 35 group B rows (survey only,
section above). Under the precedent rule of 2026-12-08 the coordinator applies:

- **Applied by precedent, the 14 candidate rows** of the survey, each on the
  precedent the survey names: `Scratch::pop` (2, rule C as for the VecDeque
  entry callers); `Scratch::new` and `Heap Drain::new` (2, no-premise as
  `empty_owner`); the two rollback guards (2, question 4 of unit 6); 
  `Scratch::from_bytes` (1, `core-semantics` as question 5 of unit 6); the
  `PeekMut` rows and `core::set_len` (7, the confirmed guard basis, with a
  Kani proof of the product `PeekMut` guard). The rows are not counted until
  the session's step 2 checks and controls pass and the coordinator reruns
  them.
- **Applied by precedent, the heap `Drain` guard (4 rows,
  `binary_heap/iter.rs:33, :46, :58, :75`)**: a `cfg(kani)`-only proof module
  inside `src/collections/binary_heap/iter.rs`, on the same conditions as
  `711ab1c` for `src/deque/iter.rs` (machine code unchanged, product-defect
  controls, rows not counted until the proof passes). If the proof fails, the
  rows stay stated and the session reports.
- **Not applied, kept stated until the owner decides**: the compaction rows
  (`compaction.rs:190, :191, :203`). Taking rule A's caller discharge for rows
  in a shared file with callers from two owners would widen rule A.
- **Stay, as reported**: the 17 String and `Hole` rows (UTF-8 out of scope;
  String owner not closed; guard plus rule C would be a new form).
