"""Issue #16, owner decision of 2026-12-17: four `get_unchecked` rows take a pinned chain.

docs/premise-proofs.md, "Owner decision: the four get_unchecked rows take a
pinned chain (2026-12-17)". The rows are `self.get_unchecked(i)` in the four
clone functions of `[T; N]` (`src/clone.rs`). Their premise `i < N` starts at
the directly verified `init::driver::run` (target `init-prefix`): it calls its
step only with `state <= index < end`. The bound reaches the rows through
`prefix::initialize` (which starts the state at 0 and passes `length` as the
end), `initialize_one` (which passes the index unchanged to the callback) and
`InitSlot::try_init_array` / `clone::array_from_fn` (which pass `N` as the
length and the index unchanged to the closure that holds the row).

`check` establishes, on the source text:

1. every body on the chain is the pinned one (sha256 of the comment-stripped,
   compacted function item), and each carries its link (`LINKS`): the start
   0, the length passed, the index passed unchanged;
2. each of the four clone functions is inside its `[T; N]` impl block;
3. the maintained contract `pinned_index_chain` has no `requires` and is the
   pinned text: it runs the product driver from 0 to `n` and proves `index < n`
   for the step.

The connection between the bodies is a text pin, not a solver proof; the rows
are reported as `no-premise@pinned-chain` (premise_status.PINNED_CHAIN),
apart from solver-proved rows. `row` admits exactly the four rows: the form
applies to no other row.
"""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = 'pinned_index_chain'
MODEL = 'tools/memory-proof/raw-owner.verus.rs'
TARGET = 'direct:init-prefix'
ARRAY_CLONE = 'impl<T: TryClone, const N: usize> TryClone for [T; N]'
ARRAY_CLONE_IN = "impl<'a, T: TryCloneIn<'a>, const N: usize> TryCloneIn<'a> for [T; N]"
# (file, enclosing impl header or None, item head) -> (sha256 of the compacted item, required links).
LINKS = {
    ('src/init/driver.rs', None, 'pub(crate) fn run<'): (
        'DRIVER', ['whilestate.get()<end{letindex=state.get();', 'letresult=step(index);',
                   '*state=Checked::new(wrapping_add(index,1));']),
    ('src/init/prefix.rs', None, 'pub(crate) unsafe fn initialize<'): (
        'INITIALIZE', ['letmutprefix=Prefix{ptr,state:Checked::new(0),};',
                       'super::driver::run(&mutprefix.state,length,|index|unsafe{initialize_one(ptr,index,initialize)})']),
    ('src/init/prefix.rs', None, 'unsafe fn initialize_one<'): (
        'INITIALIZE_ONE', ['initialize(index,&mutslot)']),
    ('src/init.rs', "impl<T, const N: usize> InitSlot<'_, [T; N]>", 'pub fn try_init_array<'): (
        'TRY_INIT_ARRAY', ['unsafe{prefix::initialize(self.ptr.cast::<T>(),N,&mutinitialize)}']),
    ('src/clone.rs', None, 'pub(crate) fn array_from_fn<'): (
        'ARRAY_FROM_FN', ["letmutinitialize=|index,slot:&mutcrate::init::InitSlot<'_,T>|{slot.write(f(index)?)",
                          'unsafe{crate::init::prefix::initialize(ptr,N,&mutinitialize)}']),
    ('src/clone.rs', ARRAY_CLONE, 'fn try_clone(&self)'): (
        'TRY_CLONE', ['array_from_fn(|i|{unsafe{self.get_unchecked(i)}.try_clone()})']),
    ('src/clone.rs', ARRAY_CLONE, 'fn try_clone_into(&self'): (
        'TRY_CLONE_INTO', ['slot.try_init_array(|i,element|{unsafe{self.get_unchecked(i)}.try_clone_into(element)})']),
    ('src/clone.rs', ARRAY_CLONE_IN, 'fn try_clone_in(&self'): (
        'TRY_CLONE_IN', ['array_from_fn(|i|{unsafe{self.get_unchecked(i)}.try_clone_in(b)})']),
    ('src/clone.rs', ARRAY_CLONE_IN, 'fn try_clone_into_in('): (
        'TRY_CLONE_INTO_IN', ['slot.try_init_array(|i,element|{unsafe{self.get_unchecked(i)}.try_clone_into_in(budget,element)})']),
}
# name -> sha256 of the compacted item, reviewed on ebfc918.
PINS = {
    'DRIVER': 'ee051c64c24ff3bc96e585f19a6b509ef2ec199065894d75f15eea54d61f52c5',
    'INITIALIZE': 'e0ecd263387dccc4e105cd30b7ca7b82b0f25e38622c186bc45efd67c59b4621',
    'INITIALIZE_ONE': '51e9c3a34cc7d46569d7e90f338bc9218a545225edee675067a5b48111d6be1a',
    'TRY_INIT_ARRAY': '8465830fd20fe0447533557d8b30e6376fab04a924d7bca253b30a04f0f09bbc',
    'ARRAY_FROM_FN': '22dac15577699eccbea57c72becc4e4b23ce4e4f4048f2b47b9d582a45dfdb28',
    'TRY_CLONE': '6126be0777e9f5d89c84c8938a8ace485fafed730ef5c9f45eda0e6bf35c376b',
    'TRY_CLONE_INTO': 'cfb47081a622232200bdbca8bb70966bd1b33f6f5915bb1d9fdbf147bd6c9e9e',
    'TRY_CLONE_IN': 'b13bf762a780242fe4b7af3d5d2721f2b66faa1236183a701438e60d5895664e',
    'TRY_CLONE_INTO_IN': '03b34098de0b283e233512add45406b534e84d6510ee8dcc76499d0b349090a6',
}
# The four rows: (file, impl context, function) of the unsafe block `self.get_unchecked(i)`.
ROWS = {('src/clone.rs', '[T;N]', name) for name in ('try_clone', 'try_clone_into', 'try_clone_in', 'try_clone_into_in')}
BLOCK = 'unsafe{self.get_unchecked(i)}'
MODEL_TEXT = ('fnpinned_index_chain(n:usize){letmutstate=crate::Checked::new(0usize);'
              'let_=crate::init::driver::run(&mutstate,n,|index:usize|->(out:Result<(),()>)requiresindex<n,'
              '{letbelow=unchecked_index_precondition(index,n);assert(below);Ok(())});}')


def compact(text):
    return re.sub(r'\s+', '', text)


def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)


def block(text, start):
    opening = text.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[opening:end]


def item(root, file, anchor, head):
    """The compacted function item `head` of `file`, inside the block of `anchor` when given."""
    text = strip_comments((Path(root) / file).read_text())
    lo, hi = 0, len(text)
    if anchor is not None:
        assert text.count(anchor) == 1, ('pinned chain impl missing or duplicated', file, anchor)
        lo = text.index(anchor)
        hi = lo + len(anchor) + len(block(text, lo + len(anchor) - 1))
    found = [m.start() for m in re.finditer(re.escape(head), text) if lo <= m.start() < hi]
    assert len(found) == 1, ('pinned chain body missing or duplicated', file, head)
    start = found[0]
    return compact(text[start:text.index('{', start)] + block(text, start))


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def check(root=ROOT):
    """Refuse the chain unless every body is the pinned one with its links and the model is requires-free."""
    for key, (name, links) in LINKS.items():
        text = item(root, *key)
        for link in links:
            assert text.count(link) == 1, ('pinned chain link changed', name, link)
        assert digest(text) == PINS[name], ('pinned chain body changed', name)
    model = compact(strip_comments((Path(root) / MODEL).read_text()))
    assert model.count(MODEL_TEXT) == 1, ('pinned chain model changed', CONTRACT)
    return sorted(PINS)


def row(contract, site):
    """True for one of the four rows bound to the chain contract; any other use is refused."""
    if contract != CONTRACT:
        return False
    context = compact(site.get('context', '')).split('<')[0]
    key = (site.get('file'), context, site.get('function'))
    assert key in ROWS and BLOCK in compact(site.get('expression', '')), ('pinned chain form applied to another row', site)
    return True
