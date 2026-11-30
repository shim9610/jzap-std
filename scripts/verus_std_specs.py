"""Build the trusted core and alloc specifications that vstd lacks and supply their import.

`tools/direct-verus/std-specs.rs` holds `assume_specification` entries for
Rust 1.95 core and alloc functions used by directly verified product code, the
opaque `external_type_specification` entries of the types those functions
take, and the uninterpreted spec functions the entries name. The product crate
is verified with `--no-cheating`, so these entries live in a separate crate,
like vstd's own `std_specs`. Before building, `check()` binds every entry to
the installed Rust source: the declaration and the documented behaviour that
the entry restates must both be present, the text of every entry is pinned
whitespace-insensitively (a changed or strengthened entry fails), and the file
may contain nothing but the pinned entries (an extra entry fails).
`python3 scripts/verus_std_specs.py --controls` runs the negative controls.
"""
import hashlib
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools/direct-verus/std-specs.rs"
CRATE = "jzap_verus_std_specs"
OUT = ROOT / "target/verification/verus-std-specs"

# Each function entry: the library (`core` or `alloc`), the file, the
# declaration and the documented behaviour that the specification restates,
# and the whole text of the `assume_specification` (compared without
# whitespace).
ENTRIES = {
    "core::hint::select_unpredictable::<T>": dict(
        library="core", file="hint.rs",
        declaration="pub const fn select_unpredictable<T>(condition: bool, true_val: T, false_val: T) -> T",
        documentation=[
            "/// This method is functionally equivalent to",
            "/// fn select_unpredictable<T>(b: bool, true_val: T, false_val: T) -> T {",
            "///     if b { true_val } else { false_val }",
        ],
        text="pub assume_specification<T>[ core::hint::select_unpredictable::<T> ](condition: bool, "
             "true_val: T, false_val: T,) -> (r: T) ensures r == if condition { true_val } else { false_val }, ;",
    ),
    # No postcondition: the entry only lets verified code call `forget`.
    "core::mem::forget::<T>": dict(
        library="core", file="mem/mod.rs",
        declaration="pub const fn forget<T>(t: T)",
        documentation=[
            '/// Takes ownership and "forgets" about the value **without running its destructor**.',
        ],
        text="pub assume_specification<T>[ core::mem::forget::<T> ](t: T);",
    ),
    # Issue #16 unit 2, storage::deallocate (approved by the owner on 2026-11-30).
    # The result is `layout_size` of the layout and nothing more.
    "core::alloc::Layout::size": dict(
        library="core", file="alloc/layout.rs",
        declaration="pub const fn size(&self) -> usize",
        documentation=["/// The minimum size in bytes for a memory block of this layout."],
        text="pub assume_specification[ core::alloc::Layout::size ](layout: &core::alloc::Layout) -> (r: usize) "
             "ensures r == layout_size(*layout), ;",
    ),
    # No postcondition: nothing is stated about the returned pointer.
    "core::ptr::NonNull::<T>::as_ptr": dict(
        library="core", file="ptr/non_null.rs",
        declaration="pub const fn as_ptr(self) -> *mut T",
        documentation=["/// Acquires the underlying `*mut` pointer."],
        text="pub assume_specification<T: core::marker::PointeeSized>[ core::ptr::NonNull::<T>::as_ptr ]"
             "(p: core::ptr::NonNull<T>) -> *mut T;",
    ),
    # No precondition and no postcondition: Verus does not model the
    # allocation; the documented safety contract stays the Rust unsafe contract.
    "alloc::alloc::dealloc": dict(
        library="alloc", file="alloc.rs",
        declaration="pub unsafe fn dealloc(ptr: *mut u8, layout: Layout)",
        documentation=[
            "/// Deallocates memory with the global allocator.",
            "/// See [`GlobalAlloc::dealloc`].",
        ],
        text="pub assume_specification[ alloc::alloc::dealloc ](ptr: *mut u8, layout: core::alloc::Layout);",
    ),
}

# Opaque external type specifications: no field, view or invariant is stated.
TYPES = {
    "core::alloc::Layout": dict(
        library="core", file="alloc/layout.rs",
        declaration="pub struct Layout {",
        documentation=["/// Layout of a block of memory."],
        text="#[verifier::external_type_specification] #[verifier::external_body] "
             "pub struct ExLayout(core::alloc::Layout);",
    ),
    "core::ptr::NonNull<T>": dict(
        library="core", file="ptr/non_null.rs",
        declaration="pub struct NonNull<T: PointeeSized> {",
        documentation=["/// `*mut T` but non-zero and [covariant]."],
        text="#[verifier::external_type_specification] #[verifier::external_body] "
             "#[verifier::reject_recursive_types(T)] "
             "pub struct ExNonNull<T: core::marker::PointeeSized>(core::ptr::NonNull<T>);",
    ),
}

# Uninterpreted spec functions: a name and a signature, no body, no axiom.
SPEC_FUNCTIONS = {
    "layout_size": "pub uninterp spec fn layout_size(layout: core::alloc::Layout) -> usize;",
}

# The crate frame: the only other text the file may contain.
FRAME = ["#![feature(sized_hierarchy)]", "extern crate alloc;", "use vstd::prelude::*;", "verus! {", "}"]

_ITEM = re.compile(
    r"pub\s+assume_specification\b[^;]*;"
    r"|#\[verifier::external_type_specification\](?:\s*#\[[^\]]*\])*\s*pub\s+struct\b[^;]*;"
    r"|pub\s+uninterp\s+spec\s+fn\b[^;]*;")


def _compact(text):
    return re.sub(r"\s+", "", text)


def _strip_comments(text):
    return "\n".join(line.split("//", 1)[0] for line in text.splitlines())


def check(text=None, library=None):
    """Bind std-specs.rs (or `text`) to the installed Rust source; refuse anything unpinned."""
    rustc = subprocess.check_output(["rustc", "--version"], text=True).strip()
    assert rustc.startswith("rustc 1.95.0 "), rustc
    if library is None:
        sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
        library = sysroot / "lib/rustlib/src/rust/library"
    text = SOURCE.read_text() if text is None else text
    code = _strip_comments(text)
    for word in ("admit", "assume(", "axiom", "broadcast", "external_fn_specification", "proof fn", "exec fn"):
        assert word not in code, ("std-specs.rs may only contain the pinned entries", word)
    items = [m.group(0) for m in _ITEM.finditer(code)]
    pinned = {_compact(e["text"]): ("function", name) for name, e in ENTRIES.items()}
    pinned.update({_compact(e["text"]): ("type", name) for name, e in TYPES.items()})
    pinned.update({_compact(t): ("spec", name) for name, t in SPEC_FUNCTIONS.items()})
    found = [_compact(item) for item in items]
    unknown = [item for item, c in zip(items, found) if c not in pinned]
    assert not unknown, ("specification text changed or unreviewed entry", unknown)
    assert sorted(found) == sorted(pinned), ("unreviewed std specification set",
                                             sorted(pinned[c][1] for c in found))
    rest = _ITEM.sub("", code)
    for line in FRAME:
        rest = rest.replace(line, "", 1)
    assert not rest.strip(), ("text outside the pinned entries", rest.strip()[:200])
    for name, entry in {**ENTRIES, **TYPES}.items():
        source = (Path(library) / entry["library"] / "src" / entry["file"]).read_text()
        assert entry["declaration"] in source, ("Rust declaration changed", name)
        for line in entry["documentation"]:
            assert line in source, ("Rust documentation changed", name, line)
    return dict(rustc=rustc, entries=sorted(ENTRIES), types=sorted(TYPES), spec_functions=sorted(SPEC_FUNCTIONS),
                source_sha256=hashlib.sha256(text.encode()).hexdigest())


# Negative controls: each edit of std-specs.rs must be refused by check().
CONTROLS = [
    ("strengthened-size", "ensures\n        r == layout_size(*layout),",
     "ensures\n        r == layout_size(*layout),\n        r > 0,"),
    ("changed-size", "r == layout_size(*layout),", "r == layout_size(*layout) + 0,"),
    ("as-ptr-postcondition", "(p: core::ptr::NonNull<T>) -> *mut T;",
     "(p: core::ptr::NonNull<T>) -> (r: *mut T) ensures r@.addr != 0, ;"),
    ("dealloc-precondition", "(ptr: *mut u8, layout: core::alloc::Layout);",
     "(ptr: *mut u8, layout: core::alloc::Layout) requires layout_size(layout) > 0, ;"),
    ("strengthened-select", "r == if condition { true_val } else { false_val },",
     "r == if condition { true_val } else { false_val },\n        r == true_val,"),
    ("forget-postcondition", "](t: T);", "](t: T) ensures false, ;"),
    ("extra-entry", "\n} // verus!",
     "\npub assume_specification[ alloc::alloc::alloc ](layout: core::alloc::Layout) -> *mut u8;\n} // verus!"),
    ("extra-spec-function", "\n} // verus!", "\npub uninterp spec fn layout_align(layout: core::alloc::Layout) -> usize;\n} // verus!"),
    ("extra-axiom", "\n} // verus!",
     "\npub broadcast axiom fn size_bound(l: core::alloc::Layout) ensures layout_size(l) < 8;\n} // verus!"),
    ("layout-with-field", "pub struct ExLayout(core::alloc::Layout);",
     "pub struct ExLayout(core::alloc::Layout);\npub closed spec fn layout_view(l: core::alloc::Layout) -> nat { 0 }"),
    ("removed-entry", "pub assume_specification<T>[ core::mem::forget::<T> ](t: T);", ""),
]


def controls():
    """Each control must be refused; also a changed pinned documentation line in a library copy."""
    text = SOURCE.read_text()
    check(text)
    results = []
    for name, old, new in CONTROLS:
        assert text.count(old) == 1, ("control anchor requires review", name)
        try:
            check(text.replace(old, new))
        except AssertionError as error:
            results.append(dict(name=name, refused=True, reason=str(error)[:160]))
            continue
        raise AssertionError(("std specification control accepted", name))
    sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
    real = sysroot / "lib/rustlib/src/rust/library"
    with tempfile.TemporaryDirectory(prefix="jzap-std-specs-") as tmp:
        for lib, rel, old, new in [("alloc", "alloc.rs", "/// Deallocates memory with the global allocator.",
                                    "/// Deallocates memory."),
                                   ("core", "alloc/layout.rs", "pub const fn size(&self) -> usize",
                                    "pub const fn size(&self) -> u32")]:
            work = Path(tmp) / ("library-" + lib)
            for name, entry in {**ENTRIES, **TYPES}.items():
                target = work / entry["library"] / "src" / entry["file"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text((real / entry["library"] / "src" / entry["file"]).read_text())
            check(text, work)
            target = work / lib / "src" / rel
            source = target.read_text()
            assert source.count(old) == 1, ("library control anchor requires review", rel)
            target.write_text(source.replace(old, new))
            try:
                check(text, work)
            except AssertionError as error:
                results.append(dict(name="library-" + rel, refused=True, reason=str(error)[:160]))
                continue
            raise AssertionError(("library control accepted", rel))
    return results


def build(binary):
    """Check and build the spec crate; return the flags that import it."""
    check()
    OUT.mkdir(parents=True, exist_ok=True)
    vir = OUT / f"{CRATE}.vir"
    rlib = OUT / f"lib{CRATE}.rlib"
    result = subprocess.run(
        [str(binary), str(SOURCE), "--crate-type", "lib", "--crate-name", CRATE,
         "--edition=2024", "--export", str(vir),
         "--compile", "-o", str(rlib)],
        cwd=OUT, capture_output=True, text=True)
    if result.returncode != 0 or not vir.exists() or not rlib.exists():
        raise RuntimeError("std specification crate did not build:\n" + result.stdout + result.stderr)
    return ["--import", f"{CRATE}={vir}", "--extern", f"{CRATE}={rlib}", "-L", str(OUT)]


if __name__ == "__main__":
    import os
    import sys
    print(check())
    if "--controls" in sys.argv:
        for row in controls():
            print("refused:", row["name"], "-", row["reason"])
    else:
        print(build(os.environ.get("JZAP_VERUS", "verus")))
