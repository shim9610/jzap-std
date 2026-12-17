"""Issue #16: `InitSlot` and `Prefix` as owners over a caller-supplied pointer (owner decision 8ade2a6).

docs/premise-proofs.md, "Owner decision: InitSlot and Prefix closed as owners over
a caller-supplied pointer (2026-12-17)":

- the two types may be closed as owners whose invariant includes the validity of
  the slot pointer; the closure proves the bodies under that invariant;
- each call of `InitSlot::new` and `prefix::initialize` is a constructor site,
  discharged only by that caller's own row; while any caller row is
  `premise-stated-not-proved` (or otherwise blocking), the owner is not closed;
- the call sites are pinned, and a scan refuses any other construction of the two
  types in `src/` outside `cfg(kani)` items, tests and comments.

This module is the mechanism. `check` scans the source: the constructor calls must
be exactly `CALL_SITES` (a new or a missing call is refused), the struct literals
and word writes of the two types must be exactly `BODY_SITES`, and the owner bodies
must be the pinned ones (`PINS`). `resolve` takes the certificate rows (every area:
the owner protocol, shared, B-tree, scratch and the others, each with its
disposition from premise_status) and reports, per owner, the caller rows found at
each call site with their dispositions, the body sites that are not covered, and
`closed`. An owner is closed only when no body site is uncovered and no caller row
is blocking; `consistent` refuses a report that says otherwise.

Body sites (coordinator acceptances of 2026-12-17, rule A, reported to the owner): each is
covered by actual-Rust Kani harnesses over real local storage (default Kani checks;
-Z uninit-checks not used, it does not compile on this crate; reads of uninitialized memory
are not instrumented), except the writes of the public unsafe `mark_initialized` and
`disarm_field`, which take `public-unsafe-caller` (TRUST_WRITES, by key). The two calls
between the owners (MUTUAL) close jointly: both owners close together or neither.
"""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from pinned_chain import compact, item, strip_comments

ROOT = Path(__file__).resolve().parents[1]
OWNERS = ('InitSlot', 'Prefix')
CALLEES = {'InitSlot': 'InitSlot::new', 'Prefix': 'prefix::initialize'}
# (owner, file, context before `<`, function) -> number of constructor calls, reviewed on 771e689.
CALL_SITES = {
    ('InitSlot', 'src/boxed.rs', 'Box', 'try_init_in'): 1,
    ('InitSlot', 'src/collections/btree_map/operations.rs', '', 'clone_node'): 2,
    ('InitSlot', 'src/init.rs', 'InitSlot', 'from_raw'): 1,
    ('InitSlot', 'src/init/prefix.rs', '', 'initialize_one'): 1,
    ('InitSlot', 'src/scratch.rs', 'Scratch', 'try_resize_with_init'): 1,
    ('InitSlot', 'src/shared.rs', 'Strong', 'try_init_in'): 1,
    ('InitSlot', 'src/shared.rs', 'Strong', 'try_init_cyclic_in'): 1,
    ('InitSlot', 'src/shared/value.rs', 'T', 'clone_into'): 1,
    ('InitSlot', 'src/vec.rs', 'Vec', 'try_resize_with_init'): 1,
    ('InitSlot', 'src/vec/convenience.rs', 'Vec', 'try_extend_from_within'): 1,
    ('InitSlot', 'src/vec/convenience.rs', 'Vec', 'try_resize_owned'): 1,
    ('Prefix', 'src/boxed/slice.rs', 'Box', 'try_init_slice_in'): 1,
    ('Prefix', 'src/clone.rs', '', 'array_from_fn'): 1,
    ('Prefix', 'src/init.rs', 'InitSlot', 'try_init_array'): 1,
    ('Prefix', 'src/shared/value.rs', '[T]', 'clone_into'): 1,
    ('Prefix', 'src/shared/value.rs', 'Strong', 'try_init_slice_in'): 1,
}
# The struct literals, word writes and word lends of the two types: (owner, kind, file, function,
# expression) -> disposition. Coordinator acceptances of 2026-12-17 (rule A, reported to the owner):
# 1a, a harness: actual-Rust Kani over real local storage, default checks (the harness names);
# 1b, `trust-boundary` with public-unsafe-caller at exactly the two writes of TRUST_WRITES.
SLOT = 'init::proofs::'
HARNESS_SLOT = (SLOT + 'closure_slot_bodies_preserve_the_invariant_at_every_type',
                SLOT + 'closure_slot_drops_each_written_value_exactly_once')
HARNESS_ARRAY = (SLOT + 'closure_try_init_array_owns_exactly_the_written_elements',
                 SLOT + 'closure_try_init_array_reads_back_at_every_type')
HARNESS_PREFIX = ('init::prefix::proofs::closure_prefix_initializes_exactly_length_elements_at_every_type',
                  'init::prefix::proofs::cleanup_owns_exactly_the_completed_prefix_and_current_slot')
TRUST_WRITES = {('InitSlot', 'write', 'src/init.rs', 'mark_initialized', 'self.initialized=true'),
                ('InitSlot', 'write', 'src/init.rs', 'disarm_field', 'self.initialized=false')}
BODY_SITES = {
    ('InitSlot', 'constructor', 'src/init.rs', 'new', 'Self{ptr,initialized,marker}'): ('harness', HARNESS_SLOT + HARNESS_ARRAY),
    ('InitSlot', 'write', 'src/init.rs', 'write', 'self.initialized=true'): ('harness', HARNESS_SLOT),
    ('InitSlot', 'write', 'src/init.rs', 'finish', 'self.initialized=false'): ('harness', HARNESS_SLOT),
    ('InitSlot', 'write', 'src/init.rs', 'try_init_array', 'self.initialized=true'): ('harness', HARNESS_ARRAY),
    ('InitSlot', 'write', 'src/init.rs', 'mark_initialized', 'self.initialized=true'): ('trust-boundary', 'public-unsafe-caller'),
    ('InitSlot', 'write', 'src/init.rs', 'disarm_field', 'self.initialized=false'): ('trust-boundary', 'public-unsafe-caller'),
    ('Prefix', 'constructor', 'src/init/prefix.rs', 'initialize', 'Prefix{ptr,state}'): ('harness', HARNESS_PREFIX),
    ('Prefix', 'write', 'src/init/prefix.rs', 'initialize', 'prefix.state=Checked::new(0)'): ('harness', HARNESS_PREFIX),
    ('Prefix', 'lend', 'src/init/prefix.rs', 'initialize', '&mutprefix.state'): ('harness', HARNESS_PREFIX + HARNESS_ARRAY),
}
# Coordinator acceptance 2: the two calls between the owners close jointly, as Vec with VecDeque.
MUTUAL = {('Prefix', 'src/init.rs', 'InitSlot', 'try_init_array'), ('InitSlot', 'src/init/prefix.rs', '', 'initialize_one')}
# The owner bodies, sha256 of the compacted, comment-stripped item, reviewed on 771e689.
BODIES = {
    'struct InitSlot': ('src/init.rs', None, 'pub struct InitSlot<'),
    'InitSlot::new': ('src/init.rs', None, 'pub(crate) unsafe fn new('),
    'InitSlot::write': ('src/init.rs', None, 'pub fn write(&mut self, value: T)'),
    'InitSlot::get': ('src/init.rs', None, 'pub fn get(&self) -> Option<&T>'),
    'InitSlot::finish': ('src/init.rs', None, 'pub(crate) fn finish(mut self)'),
    'InitSlot::drop': ('src/init.rs', "impl<T> Drop for InitSlot<'_, T>", 'fn drop(&mut self)'),
    'InitSlot::try_init_array': ('src/init.rs', None, 'pub fn try_init_array<'),
    'InitSlot::as_uninit_ptr': ('src/init.rs', None, 'pub fn as_uninit_ptr('),
    'InitSlot::mark_initialized': ('src/init.rs', None, 'pub unsafe fn mark_initialized('),
    'InitSlot::from_raw': ('src/init.rs', None, 'pub unsafe fn from_raw<'),
    'InitSlot::disarm_field': ('src/init.rs', None, 'pub unsafe fn disarm_field('),
    'struct Prefix': ('src/init/prefix.rs', None, 'struct Prefix<'),
    'Prefix::drop': ('src/init/prefix.rs', 'impl<T> Drop for Prefix<T>', 'fn drop(&mut self)'),
    'initialize_one': ('src/init/prefix.rs', None, 'unsafe fn initialize_one<'),
    'initialize': ('src/init/prefix.rs', None, 'pub(crate) unsafe fn initialize<'),
}
PINS = {
    'struct InitSlot': '84558b5dea27be5224dbe2a3fc89f87c2f012e0386b535f1a64a88fd0badc68d',
    'InitSlot::new': '70ba1c6736658cedaffff860689aefa0d719f82fff709cb181f746e70da83b01',
    'InitSlot::write': 'cffc9c3364f780fb7941f16a2972fe79d10545c889ed3216122e165b5cc709bb',
    'InitSlot::get': '3ee1a1ede1806f334f0817398fe2925709f8e6cb60119293cf36026ccc2bfec5',
    'InitSlot::finish': '6a67981c70e40eb2ac132ddbfaf422121d9ad184f262b0f2e65ae178f8bb9b56',
    'InitSlot::drop': 'a82070e6db65326f0e5a36ccc64be5271378ef197b645d368666b3a0e02e359d',
    'InitSlot::try_init_array': '8465830fd20fe0447533557d8b30e6376fab04a924d7bca253b30a04f0f09bbc',
    'InitSlot::as_uninit_ptr': '0523d7274ab481a5b269e5bc52bf6b068aa6c2f30459b327d5c863ff120ca713',
    'InitSlot::mark_initialized': 'a8f9ace9c7bdafae7a8e43e3bdad284072e78c0aa61248f33598fd4f0c777236',
    'InitSlot::from_raw': '380e7a29a4b8e26b114865c0f327e51b076606c1aac54ee21fff30a0c4c7f51f',
    'InitSlot::disarm_field': '9257a6b3e934113567fdceec79ca45b1bf6d84f0b5081e1ee1a7200a0b357305',
    'struct Prefix': '631091b604a483eb3b9a18565a049d9921b81494fe7d4c2b06b60fc45bc15382',
    'Prefix::drop': 'cc85248a77de2731e274db625b8b37ddf2dda6fd546ee486547f6b29d41427be',
    'initialize_one': '51e9c3a34cc7d46569d7e90f338bc9218a545225edee675067a5b48111d6be1a',
    'initialize': 'e0ecd263387dccc4e105cd30b7ca7b82b0f25e38622c186bc45efd67c59b4621',
}
BLOCKING = ('premise-stated-not-proved', 'unproved')


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def struct_item(root, file, head):
    """A struct item (its head to the closing brace of its field list), compacted."""
    text = strip_comments((Path(root) / file).read_text())
    assert text.count(head) == 1, ('slot owner body missing or duplicated', file, head)
    start = text.index(head)
    return compact(text[start:text.index('}', start) + 1])


def body(root, name):
    file, anchor, head = BODIES[name]
    if name.startswith('struct '):
        return struct_item(root, file, head)
    return item(root, file, anchor, head)


def constructor_calls(root, out):
    """Every call of the two constructors in src (cfg(kani) proof files excluded), from the scanner."""
    from scanner_tools import scanner
    from caller_bindings import parsed_operations
    root = Path(root)
    files = sorted(str(p.relative_to(root)) for p in (root / 'src').rglob('*.rs') if not p.name.endswith('proofs.rs'))
    rows = json.loads(subprocess.check_output([str(scanner('unsafe_sites')), *files], cwd=root, text=True))
    calls = {}
    for site in parsed_operations(rows, Path(out) / 'slot-owner-operations'):
        context = compact(site.get('context', '')).split('<')[0]
        for op in site.get('operations', []):
            name = compact(op['operation'])
            if op['kind'] != 'call':
                continue
            owner = next((o for o, callee in CALLEES.items() if name == callee or name.endswith('::' + callee)), None)
            if owner is None:
                continue
            key = (owner, site['file'], context, site['function'])
            calls[key] = calls.get(key, 0) + 1
    return calls


def body_sites(root, out):
    """The struct literals, word writes and word lends of the two types."""
    from caller_bindings import inventory
    found = set()
    for r in inventory(root, out):
        context = compact(r.get('context', '')).split('<')[0]
        if r['kind'] == 'field':
            ctor = compact(r['detail']['constructor'])
            owner = context if ctor == 'Self' and context in OWNERS else ctor if ctor in OWNERS else None
            if owner:
                found.add((owner, 'constructor', r['file'], r['function'], ctor))
        elif r['kind'] == 'write' and r['file'] in ('src/init.rs', 'src/init/prefix.rs'):
            target = compact(r['detail']['target'])
            word = target.split('.')[-1]
            owner = 'InitSlot' if word in ('ptr', 'initialized') and r['file'] == 'src/init.rs' else \
                'Prefix' if word in ('ptr', 'state') and r['file'] == 'src/init/prefix.rs' else None
            if owner:
                found.add((owner, 'write', r['file'], r['function'], compact(r['expression'])))
    # Literal field lists: the inventory gives one row per field; name the literal by its fields.
    literals = {}
    for r in inventory(root, out):
        if r['kind'] == 'field':
            context = compact(r.get('context', '')).split('<')[0]
            ctor = compact(r['detail']['constructor'])
            owner = context if ctor == 'Self' and context in OWNERS else ctor if ctor in OWNERS else None
            if owner:
                literals.setdefault((owner, 'constructor', r['file'], r['function'], ctor), []).append(compact(r['detail']['field']))
    found = {k for k in found if k[1] != 'constructor'}
    for (owner, kind, file, function, ctor), fields in literals.items():
        found.add((owner, kind, file, function, ctor + '{' + ','.join(fields) + '}'))
    # Lends of a word: `&mut` of a field of either type in its own module.
    for file, words, owner in (('src/init.rs', ('ptr', 'initialized'), 'InitSlot'), ('src/init/prefix.rs', ('ptr', 'state'), 'Prefix')):
        text = compact(strip_comments((Path(root) / file).read_text()))
        for m in re.finditer(r'&mut(\w+)\.(' + '|'.join(words) + r')\b', text):
            if m.group(1) in ('self', 'prefix'):
                head = text.rfind('fn', 0, m.start())
                function = re.match(r'fn(\w+)', text[head:]).group(1)
                found.add((owner, 'lend', file, function, m.group(0)))
    return found


def check(root=ROOT, out=None, groups=None):
    """Refuse an unpinned or missing constructor call, an unlisted or missing body site, or a changed body."""
    root = Path(root)
    out = Path(out or ROOT / 'target/verification/slot-owners')
    out.mkdir(parents=True, exist_ok=True)
    calls = constructor_calls(root, out)
    extra = sorted(k for k in calls if k not in CALL_SITES)
    assert not extra, ('slot owner constructed at an unpinned site', extra)
    changed = sorted(k for k in CALL_SITES if calls.get(k) != CALL_SITES[k])
    assert not changed, ('slot owner call site changed or missing', changed)
    found = body_sites(root, out)
    assert found == set(BODY_SITES), ('slot owner body sites changed', sorted(found ^ set(BODY_SITES)))
    for name in BODIES:
        assert PINS[name] is not None and digest(body(root, name)) == PINS[name], ('slot owner body changed', name)
    check_dispositions(root, BODY_SITES, groups)
    return dict(calls=len(CALL_SITES), bodies=len(BODIES), body_sites=len(BODY_SITES))


def check_dispositions(root, table, groups=None):
    """Every body site has a registered harness, or is one of the two trusted writes in a public unsafe fn."""
    from premise_status import TRUST_BOUNDARY_ITEMS
    if groups is None:
        from owner_closure import harness_groups
        groups = harness_groups()
    for key, (disposition, detail) in table.items():
        if disposition == 'harness':
            assert detail, ('slot owner harness entry without a harness', key)
            for name in detail:
                assert name in groups, ('slot owner harness is not in a group that the certificate runs', name)
        elif disposition == 'trust-boundary':
            assert key in TRUST_WRITES, ('slot owner trust-boundary at a write the acceptance does not list', key)
            assert detail == 'public-unsafe-caller' and detail in TRUST_BOUNDARY_ITEMS, ('slot owner trust item', key, detail)
            text = compact(strip_comments((Path(root) / key[2]).read_text()))
            assert 'pubunsafefn' + key[3] + '(' in text, ('slot owner trusted write outside a public unsafe fn', key)
        else:
            assert disposition == 'uncovered', ('slot owner disposition unknown', key, disposition)
    return True


def caller_rows(rows, key):
    """The certificate rows at one pinned call site: the unsafe block of that function holding the call."""
    owner, file, context, function = key
    callee = CALLEES[owner]
    found = []
    for row in rows:
        site = row['site']
        if site.get('file') != file or site.get('function') != function:
            continue
        if compact(site.get('context', '')).split('<')[0] != context:
            continue
        if site.get('kind') not in ('unsafe_block', 'macro_unsafe_block') or callee not in compact(site.get('expression', '')):
            continue
        found.append(dict(line=site.get('line'), contract=row['contract'], disposition=row['disposition']))
    return found


def resolve(rows, table=None):
    """Per owner: the caller rows at each pinned call site, the uncovered body sites and `closed`.

    The two owners close jointly (coordinator acceptance 2): the calls in MUTUAL are each owner's
    own body, discharged by the joint closure; both close only when neither has another blocking
    caller row or an uncovered body site, and otherwise neither closes."""
    table = BODY_SITES if table is None else table
    assert set(OWNERS) == {'InitSlot', 'Prefix'}, 'the slot owner form applied to another type'
    result = {}
    for owner in OWNERS:
        callers, blocking = [], []
        for key in sorted(k for k in CALL_SITES if k[0] == owner):
            found = caller_rows(rows, key)
            entry = dict(file=key[1], context=key[2], function=key[3], rows=found, mutual=key in MUTUAL)
            callers.append(entry)
            if key not in MUTUAL and (not found or any(r['disposition'] in BLOCKING for r in found)):
                blocking.append(entry)
        uncovered = [dict(kind=k[1], file=k[2], function=k[3], expression=k[4])
                     for k, (disposition, _) in table.items() if k[0] == owner and disposition == 'uncovered']
        result[owner] = dict(callers=callers, blocking_callers=blocking, uncovered=uncovered)
    joint = all(not row['blocking_callers'] and not row['uncovered'] for row in result.values())
    for row in result.values():
        row['closed'] = joint
    consistent(result)
    return result


def consistent(result):
    """Refuse a report that has an owner closed with a blocking caller row or an uncovered body site."""
    assert set(result) == set(OWNERS), 'the slot owner form applied to another type'
    assert len({row['closed'] for row in result.values()}) == 1, 'slot owners not closed jointly'
    for owner, row in result.items():
        if row['closed']:
            assert not row['uncovered'], ('slot owner closed with an uncovered body site', owner)
            for entry in row['callers']:
                if entry.get('mutual'):
                    continue
                assert entry['rows'] and not any(r['disposition'] in BLOCKING for r in entry['rows']), \
                    ('slot owner closed while a caller row is stated', owner, entry)
    return True
