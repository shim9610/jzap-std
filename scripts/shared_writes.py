#!/usr/bin/env python3
"""Condition (W) of the draft rule `auto-trait-shadow` (issue #16).

No function reached from a shared borrow writes through a pointer of the
borrowed value. The census is `tools/panic-audit` `shared_access` over every
non-proof file of `src/`: per function, its receiver, parameters, output
type, calls, returns and every write to memory a pointer reaches (raw writes,
copy destinations, drops and frees, `&mut` made through a dereference,
interior-mutability calls), each with the roots of its destination.

The check is a forward taint analysis from every method that takes `&self`:

1. Roots. A root `call:<id>` is expanded: a call of a crate function that
   returns only fresh storage is `fresh`; a pointer-arithmetic or accessor
   method of `core` (`add`, `as_ptr`, `cast`, ...) keeps only its receiver;
   any other call is the union of its receiver and argument roots; a struct
   literal keeps only its pointer-carrying fields. A crate function returns
   fresh storage when every root of every return is `fresh` or a parameter
   of a type that carries no pointer (least fixpoint; an external call with no
   pointer input, such as the allocator, is fresh).
2. Entries. Every function with a `&self` receiver, tainted at `self`, with
   its own type as origin.
3. Propagation. In a tainted function, a call whose receiver or argument
   expands to the tainted root taints the matching input of every candidate
   callee (resolved by name and type prefix, an over-approximation). A
   tainted function whose returns expand to the tainted root hands a shared-
   derived value to its caller; every method of each pointer-carrying crate
   type named in its output type becomes an entry with the same origin
   (callers outside the crate may call any of them).
4. Findings. A write in a tainted function whose destination expands to the
   tainted root is a violation. A write whose destination expands to a
   closure parameter or an unknown name is unresolved.
5. Per type. A finding counts against every type with an `unsafe impl Send`
   or `Sync` that contains its origin type as a field, transitively. A type
   passes (W) when none counts against it.

This is a census of the pinned source text, not of MIR. A write hidden in a
macro other than `addr_of!`/`addr_of_mut!`, or reached through a function
pointer or trait object, is not seen; names are resolved by text, not types.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCANNER = 'shared_access'
# `core` methods whose result points into, or is a view of, the receiver
# only; their arguments are integer offsets or absent.
POINTER_METHODS = {'add', 'sub', 'offset', 'byte_add', 'byte_sub', 'byte_offset', 'wrapping_add', 'wrapping_sub',
                   'wrapping_offset', 'cast', 'cast_mut', 'cast_const', 'as_ptr', 'as_mut_ptr', 'as_non_null_ptr',
                   'get_unchecked', 'get_unchecked_mut', 'as_ref', 'as_mut', 'addr', 'expose_provenance'}


UNWRAP = {'unwrap', 'expect', 'unwrap_unchecked', 'unwrap_or', 'unwrap_or_else', 'unwrap_or_default', 'ok',
          'copied', 'cloned', 'as_ref', 'as_mut', 'take', 'as_deref', 'as_deref_mut'}


def files(root=ROOT):
    return [str(p.relative_to(root)) for p in sorted((Path(root) / 'src').rglob('*.rs'))
            if not p.name.endswith('proofs.rs')]


def census(root=ROOT, paths=None):
    sys.path.insert(0, str(ROOT / 'scripts'))
    from scanner_tools import scanner
    return json.loads(subprocess.check_output([str(scanner(SCANNER)), *(paths or files(root))], cwd=root, text=True))


# Types that are not crate types: a method call on one of them reaches crate
# code only through a blanket implementation.
EXTERNAL_TYPES = {'NonNull', 'Cell', 'UnsafeCell', 'RefCell', 'Option', 'Result', 'Layout', 'PhantomData',
                  'ManuallyDrop', 'MaybeUninit', 'AtomicUsize', 'AtomicBool', 'AtomicU64', 'AtomicU32', 'Ordering',
                  'str', 'usize', 'isize', 'u8', 'u16', 'u32', 'u64', 'u128', 'i8', 'i16', 'i32', 'i64', 'i128',
                  'bool', 'char', 'f32', 'f64', 'Formatter', 'Arguments', 'Chars', 'TypeId', 'Duration'}


def generic_args(t):
    """The top-level generic arguments of a type text (`Result < Self , Error >` -> ['Self', 'Error'])."""
    t = compact(t)
    i = t.find('<')
    if i < 0:
        return []
    depth, cur, out = 0, '', []
    for ch in t[i + 1:]:
        if ch == '<':
            depth += 1
        elif ch == '>':
            if depth == 0:
                break
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur)
            cur = ''
            continue
        cur += ch
    if cur:
        out.append(cur)
    return out


def compact(t):
    return re.sub(r'\s+', '', t)


def head(type_text):
    """The head identifier of a type (`& 'a mut RawTable < K , V >` -> `RawTable`)."""
    tokens = type_text.split()
    while tokens and (tokens[0] in ('&', 'mut', 'dyn', 'impl', '&&') or tokens[0].startswith("'")):
        tokens = tokens[1:]
    t = compact(' '.join(tokens))
    m = re.match(r'^(?:\w+::)*(\w+)', t)
    return m.group(1) if m else t


class Model:
    def __init__(self, data):
        self.functions = data['functions']
        for i, f in enumerate(self.functions):
            f['index'] = i
            f['calls_by_id'] = {c['id']: c for c in f['calls']}
            f['bound'] = {}
            for b in f['bindings']:
                for n in b['names']:
                    f['bound'].setdefault(n, []).append(b)
        self.structs = {}
        for s in data['structs']:
            self.structs.setdefault(s['name'], s)
        self.aliases = {a['name']: a['type'] for a in data['aliases']}
        self.enums = {e['name'] for e in data.get('enums', [])}
        self._types = {}
        self.impls = data['impls']
        self.by_name = {}
        for f in self.functions:
            self.by_name.setdefault(f['function'], []).append(f)
        self._carry = {}
        self._cands = {}
        # What each function's return may alias: a subset of {'self', 'param:x', 'unknown'} (least fixpoint).
        self.deps = {f['index']: set() for f in self.functions}
        self._summaries()

    def expand_alias(self, t):
        for name, target in self.aliases.items():
            t = re.sub(r'\b' + name + r'\b', target, t)
        return t

    def type_carries(self, t, raw_only=False, seen=()):
        t = self.expand_alias(t)
        if 'NonNull' in t or '* const' in t or '* mut' in t or '*const' in t or '*mut' in t:
            return True
        if not raw_only and t.strip().startswith('&'):
            return True
        return any(name in self.structs and name not in seen and self.carries(name, raw_only, seen)
                   for name in re.findall(r'\b([A-Z]\w*)\b', t))

    def carries(self, name, raw_only=False, seen=()):
        key = (name, raw_only)
        if key not in self._carry:
            self._carry[key] = False
            self._carry[key] = any(self.type_carries(f['type'], raw_only, (*seen, name))
                                   for f in self.structs[name]['fields'])
        return self._carry[key]

    def param_type(self, f, name):
        for p in f['params']:
            if name in p['name'].split(','):
                return p['type']
        return None

    def crate_type(self, h):
        return h in self.structs or h in self.enums

    def blanket(self, g):
        h = head(g['context'])
        return bool(g['context']) and not self.crate_type(h) and h not in EXTERNAL_TYPES and not h.startswith('[')

    def type_of(self, f, c, depth=0):
        """The type text of a receiver chain, or None when it is not inferred."""
        if c is None or depth > 12:
            return None
        key = (f['index'], json.dumps(c, sort_keys=True))
        if key in self._types:
            return self._types[key]
        self._types[key] = None
        base, t = c['base'], None
        if base == 'self':
            t = f['context'] or None
        elif base.startswith('call:'):
            call = f['calls_by_id'].get(base[5:])
            if call and call['kind'] == 'struct':
                name = call['callee'].split('::')[-1]
                t = (f['context'] or None) if name == 'Self' else name
            elif call and call['kind'] == 'method' and not self.candidates(f, call, depth + 1):
                # An external method: a pointer method gives a raw pointer; on an
                # Option/Result, an unwrapping method gives the payload type;
                # any other gives an external type.
                recv = self.type_of(f, call.get('chain'), depth + 1)
                if call['callee'] in POINTER_METHODS:
                    t = '*mut _'
                elif recv is not None and head(recv) in ('Option', 'Result') and call['callee'] in UNWRAP:
                    args = generic_args(recv)
                    t = args[0] if args else None
                elif recv is not None:
                    t = 'external'
            elif call:
                outs = set()
                for g in self.candidates(f, call, depth + 1):
                    o = g['output']
                    outs.add(re.sub(r'\bSelf\b', compact(g['context']) or 'Self', compact(o)) if o else None)
                if len(outs) == 1:
                    t = outs.pop()
        elif self.param_type(f, base) is not None:
            t = self.param_type(f, base)
        else:
            decls = [d for d in f.get('declared', []) if d['name'] == base]
            types = {d['type'] or self.type_of(f, d['init'], depth + 1) for d in decls}
            if len(types) == 1:
                t = types.pop()
        for step in c['steps']:
            if t is None:
                break
            if step == '?':
                if head(t) in ('Result', 'Option'):
                    args = generic_args(t)
                    t = args[0] if args else None
                continue
            s = self.structs.get(head(self.expand_alias(t)))
            fields = {fl['name']: fl['type'] for fl in s['fields']} if s else {}
            t = fields.get(step)
        self._types[key] = t
        return t

    def candidates(self, f, call, depth=0):
        key = (f['index'], call['id'])
        if key in self._cands:
            return self._cands[key]
        name = call['callee'].split('::')[-1]
        pool = self.by_name.get(name, [])
        out = None
        if call['kind'] == 'method':
            pool = [g for g in pool if g['receiver'] != 'none']
            t = self.type_of(f, call.get('chain'), depth)
            out = pool
            if t is not None:
                h = head(self.expand_alias(t))
                if h in f.get('generics', []) or h == 'external':
                    # A generic or external receiver: its methods are its own
                    # type's (composition, see the module doc) or `core`'s.
                    out = [g for g in pool if self.blanket(g)]
                elif self.crate_type(h):
                    out = [g for g in pool if head(g['context']) == h or self.blanket(g)]
                elif h in EXTERNAL_TYPES or h.startswith(('[', '*', '(')):
                    out = [g for g in pool if self.blanket(g)]
        else:
            prefix = call['callee'].split('::')[:-1]
            if prefix and prefix[-1] == 'Self':
                out = [g for g in pool if head(g['context']) == head(f['context'])]
            elif prefix and prefix[-1][:1].isupper():
                out = [g for g in pool if head(g['context']) == prefix[-1]]
            else:
                out = [g for g in pool if not g['context']]
        if depth == 0:
            self._cands[key] = out
        return out

    def field_type(self, type_text, field):
        s = self.structs.get(head(self.expand_alias(type_text or '')))
        if s is None:
            return None
        return {fl['name']: fl['type'] for fl in s['fields']}.get(field)

    def map_dep(self, g, call, dep):
        """The caller's roots for one entry of the callee's return summary."""
        base = dep.split('.')[0]
        if base == 'self':
            if call['kind'] == 'method':
                return list(call['receiver'] or [])
            return list(call['args'][0]) if call['args'] else []
        if base.startswith('param:'):
            names = [p['name'].split(',')[0] for p in g['params']]
            name = base[6:]
            if name not in names:
                return ['unknown:' + dep]
            k = names.index(name)
            if call['kind'] == 'path' and g['receiver'] != 'none':
                k += 1
            return list(call['args'][k]) if k < len(call['args']) else []
        return ['unknown:' + dep]

    def local_type(self, f, name):
        decls = [d for d in f.get('declared', []) if d['name'] == name]
        types = {d['type'] or self.type_of(f, d['init']) for d in decls}
        return types.pop() if len(types) == 1 else None

    def expand(self, f, roots, _active=None):
        out, seen, stack = set(), set(), list(roots)
        active = _active if _active is not None else set()
        while stack:
            r = stack.pop()
            if r in seen:
                continue
            seen.add(r)
            if r.startswith('local:'):
                name, _, field = r[6:].partition('.')
                if (f['index'], r) in active:
                    continue
                active.add((f['index'], r))
                local_type = self.local_type(f, name)
                for b in f['bound'].get(name, []):
                    if b['field']:
                        if field and b['field'] != field:
                            continue
                        ft = self.field_type(local_type, b['field']) if local_type else None
                        if ft is not None and not self.type_carries(ft):
                            continue
                    rest = r[6:].partition('.')[2]
                    if b['field']:
                        rest = rest.partition('.')[2]
                    for x in self.expand(f, set(b['roots']), active):
                        if rest and not x.startswith(('fresh', 'unknown', 'closure')):
                            x = x + '.' + rest
                        out.add(x)
                active.discard((f['index'], r))
                continue
            if not r.startswith('call:'):
                out.add(r)
                continue
            c = f['calls_by_id'].get(r[5:])
            if c is None:
                out.add('unknown:' + r)
                continue
            if c['kind'] == 'struct':
                name = head(f['context']) if c['callee'].split('::')[-1] == 'Self' else c['callee'].split('::')[-1]
                s = self.structs.get(name)
                types = {fl['name']: fl['type'] for fl in s['fields']} if s else None
                for field, rs in c['fields'].items():
                    if types is not None and field in types and not self.type_carries(types[field]):
                        continue
                    stack.extend(rs)
                continue
            cands = self.candidates(f, c)
            if cands:
                for g in cands:
                    for dep in self.deps[g['index']]:
                        stack.extend(self.map_dep(g, c, dep))
                continue
            if c['kind'] == 'method' and c['callee'] in POINTER_METHODS:
                stack.extend(c['receiver'] or [])
                continue
            stack.extend([x for a in c['args'] for x in a] + list(c['receiver'] or []))
        return out

    def _summaries(self):
        while True:
            changed = False
            for f in self.functions:
                deps = set()
                for r in self.expand(f, set(f['returns'])):
                    base = r.split('.')[0]
                    if base == 'self' or base.startswith('param:'):
                        t = f['context'] if base == 'self' else self.param_type(f, base[6:])
                        if base != 'self' and t is not None and not self.type_carries(t) \
                                and not re.fullmatch(r'[A-Z]\w*', compact(t)):
                            continue
                        deps.add(base)
                    elif base.startswith(('closure:', 'unknown:')):
                        deps.add('unknown')
                if not deps <= self.deps[f['index']]:
                    self.deps[f['index']] |= deps
                    changed = True
            if not changed:
                return

    def tainted(self, f, root, taint):
        """Whether `root` (a base and a field path) in f reaches the raw
        pointers of the tainted input: the type at the end of the path carries
        a raw pointer, or a step's type is not known."""
        base, *path = root.split('.')
        if base != taint:
            return False
        t = f['context'] if base == 'self' else self.param_type(f, base[6:])
        for step in path:
            if t is None:
                return True
            t = self.field_type(t, step)
        return True if t is None else (not path or self.type_carries(t, raw_only=True))

    def output_types(self, f):
        return [n for n in re.findall(r'\b([A-Z]\w*)\b', self.expand_alias(f['output']))
                if n in self.structs and self.carries(n, raw_only=True)]

    def check(self, domain=None):
        """Forward taint from every `&self` method. With `domain` (a set of files),
        entries and callees are limited to it, and a tainted argument handed to a
        crate function outside it is a `boundary` finding."""
        findings, state, queue = [], {}, []
        inside = (lambda g: g['file'] in domain) if domain else (lambda g: True)
        for f in self.functions:
            if f['receiver'] == 'ref' and inside(f):
                queue.append((f['index'], 'self', head(f['context']), ()))
        while queue:
            fi, inp, origin, path = queue.pop()
            key = (fi, inp, origin)
            if key in state:
                continue
            state[key] = path
            f = self.functions[fi]
            taint = 'self' if inp == 'self' else 'param:' + inp
            step = (*path, (head(f['context']), f['function'], inp))
            for w in f['writes']:
                dest = self.expand(f, set(w['dest']))
                if any(self.tainted(f, r, taint) for r in dest):
                    findings.append(dict(kind='violation', origin=origin, function=f, write=w, path=step, root=None))
                for r in dest:
                    if r.startswith(('closure:', 'unknown:')):
                        findings.append(dict(kind='unresolved', origin=origin, function=f, write=w, path=step, root=r))
            for c in f['calls']:
                if c['kind'] == 'struct':
                    continue
                positions = [('receiver', c['receiver'])] if c['kind'] == 'method' else []
                positions += list(enumerate(c['args']))
                for pos, roots in positions:
                    if not any(self.tainted(f, r, taint) for r in self.expand(f, set(roots))):
                        continue
                    cands = self.candidates(f, c)
                    outside = [g for g in cands if not inside(g)]
                    if outside:
                        findings.append(dict(kind='boundary', origin=origin, function=f,
                                             write=dict(op='call:' + c['callee'], line=c['line'], dest=[]), path=step,
                                             root='%s -> %s' % (pos, ', '.join(sorted({g['file'] + ':' + g['function'] for g in outside})))))
                    for g in [g for g in cands if inside(g)]:
                        names = [p['name'].split(',')[0] for p in g['params']]
                        if pos == 'receiver':
                            target = 'self'
                        elif c['kind'] == 'method':
                            target = names[pos] if pos < len(names) else None
                        elif g['receiver'] != 'none':
                            target = 'self' if pos == 0 else (names[pos - 1] if pos - 1 < len(names) else None)
                        else:
                            target = names[pos] if pos < len(names) else None
                        if target and target != 'self':
                            pt = self.param_type(g, target)
                            if pt is not None and not self.type_carries(pt) and not re.fullmatch(r'[A-Z]\w*', compact(pt)):
                                continue
                        if target:
                            queue.append((g['index'], target, origin, step))
            if any(self.tainted(f, r, taint) for r in self.expand(f, set(f['returns']))):
                for t in self.output_types(f):
                    for g in self.functions:
                        if head(g['context']) == t and g['receiver'] != 'none' and inside(g):
                            queue.append((g['index'], 'self', origin, (*step, ('returns', t, ''))))
        return findings, state

    def containers(self, name):
        out, changed = {name}, True
        while changed:
            changed = False
            for s in self.structs.values():
                if s['name'] in out:
                    continue
                pattern = r'\b(' + '|'.join(map(re.escape, sorted(out))) + r')\b'
                if any(re.search(pattern, self.expand_alias(fl['type'])) for fl in s['fields']):
                    out.add(s['name'])
                    changed = True
        return out

    def auto_impls(self):
        return [i for i in self.impls if i['unsafe'] and i['trait'] in ('Send', 'Sync')]


def report(root=ROOT, data=None, domain=None):
    model = Model(data if data is not None else census(root))
    findings, state = model.check(domain)
    impls = model.auto_impls()
    types = sorted({head(i['self']) for i in impls})
    per_type = {t: [] for t in types}
    containers = {}
    for r in findings:
        o = r['origin']
        if o not in containers:
            containers[o] = model.containers(o) if o else set()
        for t in types:
            if t in containers[o]:
                per_type[t].append(r)

    def show(r):
        f = r['function']
        return dict(kind=r['kind'], origin=r['origin'], file=f['file'], context=head(f['context']),
                    function=f['function'], receiver=f['receiver'], op=r['write']['op'], line=r['write']['line'],
                    root=r.get('root'), path=[list(p) for p in r['path']])
    return dict(impls=[dict(file=i['file'], line=i['line'], trait=i['trait'], type=head(i['self']), self=i['self'],
                            generics=i['generics'], where=i['where']) for i in impls],
                reached=len(state),
                types={t: dict(passes=not v, findings=[show(r) for r in v]) for t, v in per_type.items()},
                all=[show(r) for r in findings])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    out = report()
    if args.json:
        print(json.dumps(out, indent=1))
        return
    print('reached', out['reached'])
    for t, v in out['types'].items():
        print(t, 'pass' if v['passes'] else 'FINDINGS %d' % len(v['findings']))
        seen = set()
        for r in v['findings']:
            k = (r['kind'], r['file'], r['function'], r['line'], r['root'])
            if k in seen:
                continue
            seen.add(k)
            print('   ', r['kind'], r['origin'], r['file'], r['context'], r['function'], r['receiver'], r['op'],
                  r['line'], r['root'], ' > '.join(':'.join(p) for p in r['path'][-4:]))


if __name__ == '__main__':
    main()
