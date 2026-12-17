"""Issue #16: the basis `instantiated-kani+trust@fresh-allocation` (coordinator acceptance of 2026-12-17).

The owner decision "the pointer returned by storage::allocate (2026-12-17)"
(docs/premise-proofs.md) splits the pointer premise in two:

1. what the system allocator returns is the fixed trust item `allocator-storage`;
2. what the library's own body does with it is proved on the product source: the
   actual-Rust Kani harness `PART2_HARNESS` runs `storage::allocate` and
   `allocate_zeroed` with the two allocator entries replaced by a model that
   returns an arbitrary address, over every valid Layout and every Accounting
   variant, and asserts that `Ok` holds the allocator's non-null result
   unchanged or, at zero size, the address `layout.align()`.

The coordinator accepted, under rule A and reported to the owner after the fact,
a basis that composes those two facts at exactly two call sites (`SITES`): the
fresh `Ok` pointer of `storage::allocate` handed to `InitSlot::new` in
`Box::try_init_in`, and to `prefix::initialize` in `Box::<[T]>::try_init_slice_in`.
`check` establishes mechanically:

(i) the part-2 receipt: the harness ran in its certificate group with exit 0 and
    no counterexample, and each control of `PART2_CONTROLS` was detected;
(ii) the trust item is `allocator-storage`, an item of the fixed list;
(iii) the layout fact: `Layout::new::<T>()` (core-semantics) at the first site; at
    the second, the `Ok` of `crate::layout::array::<T>(len)` immediately before,
    whose group `layout` passed;
(iv) each function body is pinned by sha256, and the text check holds: the
    pointer passed to the call is the `storage::allocate` result of that same
    body, with the same layout expression in the `AllocationGuard` that follows,
    and nothing but the cast and that guard between the allocation and the call.

That the fresh storage is unwritten and exclusive against the local guard rests
on the pinned body, reviewed; it is not solver-proved. `row` admits the two sites
only; the basis applies to no other row.
"""
import re
from pathlib import Path

from pinned_chain import compact, digest, item

ROOT = Path(__file__).resolve().parents[1]
BASIS = 'instantiated-kani+trust@fresh-allocation'
CHECKED = 'fresh-allocation:checked'
TRUST_ITEM = 'allocator-storage'
PART2_GROUP = 'budget'
PART2_HARNESS = 'proofs::allocate_pointer::allocate_returns_the_allocator_result_or_an_aligned_address'
PART2_CONTROLS = ('fresh-allocation-pointer-offset', 'fresh-allocation-zero-size-unaligned',
                  'fresh-allocation-null-accepted')
LAYOUT_GROUP = 'layout'
EXCLUSIVITY = 'exclusivity: pinned body, reviewed, not solver-proved'
# (file, function) -> (contract, item head, sha256 of the compacted item reviewed on ec08913,
# the layout expression, the call block, the text that must precede the allocation).
SITES = {
    ('src/boxed.rs', 'try_init_in'): dict(
        contract='fresh_allocation_slot_caller', head='pub fn try_init_in<',
        pin='64ea7e89a89418cff9d2d23347143ac4eb4d0bd0fd444b95e8f0854aa57f5153',
        layout='Layout::new::<T>()', call='unsafe{crate::init::InitSlot::new(ptr)}', before='->Result<Self,InitError<I::Error>>{',
        guard='guard', binding='letmutslot='),
    ('src/boxed/slice.rs', 'try_init_slice_in'): dict(
        contract='fresh_allocation_prefix_caller', head='pub fn try_init_slice_in<',
        pin='2271073d5cec554e989f16dade4102c6d0d2a355ab1d0b458669048cb013bdba',
        layout='layout', call='unsafe{crate::init::prefix::initialize(ptr,len,&mutinitialize)}',
        before='letlayout=crate::layout::array::<T>(len).map_err(InitError::Storage)?;',
        guard='allocation', binding=''),
}
CONTRACTS = {row['contract'] for row in SITES.values()}


def site_text(root, key):
    """The compacted, comment-stripped item of one admitted site."""
    return item(root, key[0], None, SITES[key]['head'])


def check_body(root, key):
    """(iii) and (iv): the pinned body, the allocation passed to the call, the layout fact."""
    row = SITES[key]
    text = site_text(root, key)
    layout = re.escape(row['layout'])
    sequence = (re.escape(row['before']) + r'letptr=storage::allocate\(' + layout + r',policy\.budget\(\)\)'
                r'\.map_err\(InitError::Storage\)\?\.cast::<T>\(\);'
                r'let' + row['guard'] + r'=AllocationGuard\(ptr\.cast\(\),' + layout + r',policy\.budget\(\)\);'
                + re.escape(row['binding'] + row['call']))
    assert len(re.findall(sequence, text)) == 1, ('fresh allocation not passed directly to the call', key)
    # The pointer is bound once and never reassigned or lent mutably.
    assert text.count('letptr=') == 1 and not re.search(r'(?<![A-Za-z0-9_])ptr=', text.replace('letptr=', '')) \
        and '&mutptr' not in text, ('fresh allocation pointer rebound', key)
    if row['layout'] == 'layout':
        assert text.count('letlayout=') == 1, ('layout rebound', key)
    assert digest(text) == row['pin'], ('fresh allocation body changed', key)


def check_receipt(foundation):
    """(i) the part-2 harness and its controls, (iii) the layout group, from the foundation summary."""
    assert foundation is not None and foundation.get('status') == 'pass', 'fresh allocation receipt missing'
    groups = {row['group']: row for row in foundation.get('groups', [])}
    assert PART2_GROUP in groups and LAYOUT_GROUP in groups, 'fresh allocation receipt missing'
    runs = [run for run in groups[PART2_GROUP].get('kani_extra', []) if PART2_HARNESS in run.get('harnesses', [])]
    assert len(runs) == 1 and runs[0]['exit_code'] == 0 and not runs[0]['solver_counterexample'], \
        ('fresh allocation part-2 harness not verified', PART2_HARNESS)
    detected = {row['name'] for row in foundation.get('controls', []) if row.get('detected')}
    assert set(PART2_CONTROLS) <= detected, ('fresh allocation control not detected', sorted(set(PART2_CONTROLS) - detected))


def check(root=ROOT, foundation=None, item_name=TRUST_ITEM):
    """Refuse the basis unless (i) to (iv) hold on this source and receipt."""
    from premise_status import TRUST_BOUNDARY_ITEMS
    assert item_name == 'allocator-storage' and item_name in TRUST_BOUNDARY_ITEMS, \
        ('fresh allocation trust item outside the fixed list', item_name)
    check_receipt(foundation)
    for key in SITES:
        check_body(root, key)
    return sorted(row['contract'] for row in SITES.values())


def row(contract, site):
    """True for one of the two admitted rows; the contract on any other row is refused."""
    if contract not in CONTRACTS:
        return False
    key = (site.get('file'), site.get('function'))
    assert key in SITES and SITES[key]['contract'] == contract \
        and compact(site.get('expression', '')) == SITES[key]['call'], ('fresh allocation basis applied to another row', site)
    return True
