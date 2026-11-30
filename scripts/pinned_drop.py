#!/usr/bin/env python3
"""Pin the `Drop` bodies of the local and concurrent ledgers and their verified models.

Unit 2 of issue #16 (docs/premise-proofs.md, "Ledger proof with real ghost
parameters"). Verus cannot verify a `Drop` impl that writes the ledger: a
`Drop` impl takes no ghost parameter and may open no invariant. Each `Drop`
body therefore has a model, `drop_model`, in a `cfg(verus_keep_ghost)`
`#[verus_verify]` impl, that the `local-budget` direct target verifies under
`--no-cheating`; the two `Drop` bodies of the concurrent ledger
(`ConcurrentReservation`, `ConcurrentCharge` in `src/budget/concurrent.rs`)
likewise have models verified by the `concurrent-budget` target. This check
binds each model to its `Drop` body:

- the whole `fn drop` item and the whole model impl are pinned by SHA-256, so
  any change to either (or to the model's specification) fails until the pin
  is reviewed and updated;
- with every `#[cfg(verus_keep_ghost)]` argument and `#[cfg(verus_keep_ghost)]
  proof! { .. }` statement removed, the two bodies are equal token for token
  (whitespace and trailing commas before `)` ignored);
- the `Drop` body's ghost arguments are only `Tracked::assume_new()` forms (the
  unverified `Drop` has no ghost state to pass), and the model contains no
  `assume_new`, `external` or `admit`/`assume`.

Trusted (docs, trust item): each `Drop` body is this pinned text, and Rust runs
`drop` at most once per value, with its fields intact, and not after
`mem::forget`; so the verified model's specification stands for the `Drop`.
The check reads text; it fails closed when an expected block is missing or
appears twice.
"""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'src/budget.rs'
GHOST = '#[cfg(verus_keep_ghost)]'
DROP_ARGS = {'&Tracked::assume_new()', '&mut Tracked::assume_new()', 'Tracked::assume_new()'}
MODEL_HEADER = 'pub(crate) fn drop_model(&mut self, g: &mut Tracked<LedgerGhost>, token: Tracked<Token>) {'
CONCURRENT = 'src/budget/concurrent.rs'
CONCURRENT_HEADER = 'pub(crate) fn drop_model(&mut self, token: Tracked<Token>) {'
# sha256 of the `fn drop` item text and of the model impl block text; the
# source file and model header default to the local ledger's.
PINS = {
    'Reservation': dict(drop='4fe94da4a05bd615013d77733c5bfd803bc19e39945900cdf4504edd7fe05959',
                        model='01d9a664f8c738bec04fbfc0f85f3db2a79a7d9dad84923912f3e9a7315e5b17'),
    'Charge': dict(drop='583b82177a830a6a190debc5fc9d1c8a88f958173449e1b2d9190783ddf3cca7',
                   model='f593f5cbe2eae370fc63ce78531703637cabfb1d1f47a21be59409564598b332'),
    'ConcurrentReservation': dict(source=CONCURRENT, header=CONCURRENT_HEADER, target='concurrent-budget',
                                  drop='8527e6f4bdb1b2866bb7e332aa4d10106c4768268b1c896cd38d015b27f0276d',
                                  model='27a8955d141b888fe93706a6a04f53d2a4d5c5680b432325e90f25bdd611d603'),
    'ConcurrentCharge': dict(source=CONCURRENT, header=CONCURRENT_HEADER, target='concurrent-budget',
                             drop='8527e6f4bdb1b2866bb7e332aa4d10106c4768268b1c896cd38d015b27f0276d',
                             model='a5b27c4cdcca1775cd6e7bfe53c6027300f79cac96492fb8b6de6ef5d235fef9'),
}


def matching(text, start):
    """Index just past the brace block that opens at text[start] == '{'."""
    assert text[start] == '{', 'expected a block'
    depth = 0
    for i in range(start, len(text)):
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return i + 1
    raise AssertionError('unbalanced block')


def once(text, needle, what):
    assert text.count(needle) == 1, ('pinned Drop: expected exactly one', what, text.count(needle))
    return text.index(needle)


def drop_item(text, ty):
    """The `fn drop` item of `impl Drop for TY<'_>` and its body."""
    impl = once(text, f"impl Drop for {ty}<'_> {{", 'Drop impl of ' + ty)
    block = text[impl:matching(text, text.index('{', impl))]
    start = once(block, '    #[inline]\n    fn drop(&mut self) {', 'fn drop of ' + ty)
    item = block[start:matching(block, block.index('{', block.index('fn drop')))]
    rest = (block[:start] + block[start + len(item):]).strip()
    assert re.sub(r'\s+', '', rest) == f"implDropfor{ty}<'_>{{}}", ('Drop impl holds more than fn drop', ty)
    body = item[item.index('{') + 1:-1]
    return item, body


def model_item(text, ty, model_header=MODEL_HEADER):
    """The verification-only impl holding `drop_model` of TY and its body."""
    header = f"#[cfg(verus_keep_ghost)]\n#[verus_verify]\nimpl {ty}<'_> {{"
    impl = once(text, header, 'model impl of ' + ty)
    block = text[impl:matching(text, impl + len(header) - 1)]
    assert block.count('fn ') == 1 and block.count(model_header) == 1, ('model impl holds more than drop_model', ty)
    start = block.index(model_header) + len(model_header) - 1
    body = block[start + 1:matching(block, start) - 1]
    return block, body


def split_args(text):
    """Top-level comma-separated pieces of an argument list body."""
    parts, depth, cur = [], 0, ''
    for ch in text:
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        if ch == ',' and depth == 0:
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    parts.append(cur)
    return parts


def strip_ghost(body):
    """Remove `#[cfg(verus_keep_ghost)]` proof! statements and call arguments.

    Returns the stripped text and the list of removed argument expressions.
    """
    removed = []
    while True:
        i = body.find(GHOST)
        if i < 0:
            break
        after = body[i + len(GHOST):]
        lead = len(after) - len(after.lstrip())
        rest = after.lstrip()
        if rest.startswith('proof!'):
            open_at = i + len(GHOST) + lead + rest.index('{')
            end = matching(body, open_at)
            body = body[:i] + body[end:]
            continue
        # An argument: it ends at the next top-level ',' or ')'.
        start = i + len(GHOST) + lead
        depth = 0
        j = start
        while j < len(body):
            ch = body[j]
            if ch in '([{':
                depth += 1
            elif ch in ')]}':
                if depth == 0:
                    break
                depth -= 1
            elif ch == ',' and depth == 0:
                break
            j += 1
        removed.append(re.sub(r'\s+', ' ', body[start:j]).strip())
        # Drop the separating comma before the attribute (or after it).
        k = i
        while k > 0 and body[k - 1].isspace():
            k -= 1
        if k > 0 and body[k - 1] == ',':
            body = body[:k - 1] + body[j:]
        elif j < len(body) and body[j] == ',':
            body = body[:i] + body[j + 1:]
        else:
            body = body[:i] + body[j:]
    return body, removed


def tokens(text):
    return re.sub(r',(?=\))', '', re.sub(r'\s+', '', text))


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def check(root=ROOT, pins=None):
    pins = PINS if pins is None else pins
    texts = {}
    rows = []
    for ty, pin in pins.items():
        source = pin.get('source', SOURCE)
        text = texts.setdefault(source, (Path(root) / source).read_text())
        drop, drop_body = drop_item(text, ty)
        model, model_body = model_item(text, ty, pin.get('header', MODEL_HEADER))
        assert sha(drop) == pin['drop'], ('pinned Drop body changed', ty, sha(drop))
        assert sha(model) == pin['model'], ('pinned Drop model changed', ty, sha(model))
        stripped_drop, drop_args = strip_ghost(drop_body)
        stripped_model, _ = strip_ghost(model_body)
        assert GHOST not in stripped_drop and GHOST not in stripped_model, ('unrecognized ghost form', ty)
        assert 'proof!' not in stripped_drop, ('proof block in the Drop body', ty)
        assert set(drop_args) <= DROP_ARGS, ('Drop ghost argument other than assume_new', ty, drop_args)
        for word in ('assume_new', 'external', 'admit', 'assume('):
            assert word not in model, ('model may not hold', word, ty)
        assert tokens(stripped_drop) == tokens(stripped_model), ('Drop model is not the Drop body', ty)
        rows.append(dict(type=ty, source=source, target=pin.get('target', 'local-budget'),
                         drop_sha256=sha(drop), model_sha256=sha(model),
                         executable_tokens=tokens(stripped_drop), drop_ghost_arguments=drop_args))
    return dict(source=SOURCE, sources=sorted(texts), models=rows,
                trusted='each Drop body is the pinned text; Rust runs drop at most once per value, '
                        'with its fields intact, and not after mem::forget')


if __name__ == '__main__':
    import json
    print(json.dumps(check(), indent=1))
