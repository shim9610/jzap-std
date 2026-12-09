#!/usr/bin/env python3
"""Condition (W) of the draft rule `auto-trait-shadow`, on the compiler's MIR.

Owner decision of 2026-12-08 ("Auto-trait rows: owner decision on the form
of (W)", option a). The MIR text is produced from the unchanged product source
by the pinned nightly toolchain that Kani uses (`TOOLCHAIN`, flags `FLAGS`);
both are recorded with each run. No product file changes.

The check is a taint analysis over that text:

1. Entries. Every function of the crate whose `self` parameter `_1` has type
   `&T` for the checked type `T`; `_1` is tainted.
2. Values. Inside a function, a local whose type can carry a pointer (a raw
   pointer, `NonNull`, a reference, a closure, a type parameter, or a crate
   struct that holds one of these) becomes tainted when it is assigned from a
   right-hand side that mentions a tainted local. Locals of other types
   (integers, `Layout`, ...) are never tainted.
3. Writes (violations). A statement that stores through a dereference of a
   tainted local; a `&mut` made through such a dereference; a
   `copy_nonoverlapping` whose destination mentions a tainted local; a `drop`
   of a place through such a dereference; a call of a `core`/`alloc`
   function of the pinned table `CORE_WRITES` whose written argument is
   tainted (raw writes, copies, drops, frees, atomics, `Cell`).
4. Calls. A call of a crate function (resolved from the printed path to its
   definition, through the impl's self type and trait) is followed with the
   tainted arguments as tainted parameters, and its return taints the
   destination. A call of a closure is followed through its definition: a
   type parameter whose argument is a closure is substituted in the callee
   context. A call of a `core`/`alloc` function of `CORE_READS` passes taint
   from its arguments to its result and writes nothing. A call on a type
   parameter's own trait (`<K as Hash>::hash`, `<P as AllocationPolicy>::budget`)
   with tainted arguments is recorded as `parameter-code` (the type
   parameter's own code; reported separately, not passed silently). Any other
   call that receives a tainted value (an external function not in the
   tables, a function pointer, a trait object, a crate path that does not
   resolve) is `unresolved` and fails the check.
5. A type passes (W) when no violation and no unresolved call is reached
   from its entries.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
TOOLCHAIN = 'nightly-2026-08-21'
FLAGS = ['-Zunpretty=mir', '-Ztrim-diagnostic-paths=no']

RANK = {None: 0, 'HOLDER': 1, 'INT': 2, 'ROOT': 3, 'PTR': 4}
# Casts that carry a pointer through an integer and back.
PROVENANCE_CASTS = ('(Transmute)', '(PointerExposeProvenance)', '(PointerWithExposedProvenance)')
INTEGER = re.compile(r'^(usize|isize|u8|u16|u32|u64|u128|i8|i16|i32|i64|i128)$')
PRIMITIVES = {'usize', 'isize', 'u8', 'u16', 'u32', 'u64', 'u128', 'i8', 'i16', 'i32', 'i64', 'i128', 'bool', 'char',
              'f32', 'f64', 'str', 'never'}
# Types that hold no pointer whatever their arguments are (data-free or plain).
PLAIN = {'Layout', 'LayoutError', 'PhantomData', 'Ordering', 'TypeId', 'Duration', 'Error', 'Infallible',
         'Alignment', 'NonZero', 'Wrapping', 'Ordering'}

# Core and alloc functions that write to memory: (path regex, written argument indices).
CORE_WRITES = [
    (r'^core::ptr::(write|write_unaligned|write_volatile|write_bytes|drop_in_place|replace)$', (0,)),
    (r'^core::ptr::(copy|copy_nonoverlapping)$', (1,)),
    (r'^core::ptr::(swap|swap_nonoverlapping)$', (0, 1)),
    (r'^core::ptr::(mut_ptr|const_ptr)::<impl \*(mut|const) .*>::(write|write_unaligned|write_volatile|write_bytes|'
     r'drop_in_place|replace|copy_from|copy_from_nonoverlapping|as_mut|as_uninit_mut)$', (0,)),
    (r'^core::ptr::(mut_ptr|const_ptr)::<impl \*(mut|const) .*>::(copy_to|copy_to_nonoverlapping)$', (1,)),
    (r'^core::ptr::(mut_ptr|const_ptr)::<impl \*(mut|const) .*>::swap$', (0, 1)),
    (r'^core::ptr::NonNull(?:::<.*>)?::(write|write_unaligned|write_volatile|write_bytes|drop_in_place|replace|copy_from|'
     r'copy_from_nonoverlapping|as_mut|as_uninit_mut|as_uninit_slice_mut)$', (0,)),
    (r'^core::ptr::NonNull(?:::<.*>)?::(copy_to|copy_to_nonoverlapping)$', (1,)),
    (r'^core::slice::(raw::)?from_raw_parts_mut$', (0,)),
    (r'^core::mem::(swap)$', (0, 1)),
    (r'^core::mem::(replace|take)$', (0,)),
    (r'^alloc::alloc::(dealloc|realloc)$', (0,)),
    (r'^core::sync::atomic::Atomic\w*(?:::<.*>)?::(store|swap|fetch_\w+|compare_exchange|compare_exchange_weak|get_mut)$', (0,)),
    (r'^core::cell::(Cell|RefCell)(?:::<.*>)?::(set|replace|take|swap|update|borrow_mut|get_mut)$', (0,)),
    (r'^core::mem::MaybeUninit(?:::<.*>)?::(write|as_mut_ptr|assume_init_mut|assume_init_drop)$', (0,)),
]
# Core and alloc functions that read or derive pointers and write nothing.
CORE_READS = [
    r'^core::ptr::(read|read_unaligned|read_volatile|null|null_mut|slice_from_raw_parts|slice_from_raw_parts_mut|'
    r'without_provenance|without_provenance_mut|addr_of|eq|dangling|dangling_mut|with_exposed_provenance)$',
    r'^core::ptr::(mut_ptr|const_ptr)::<impl \*(mut|const) .*>::(add|sub|offset|byte_add|byte_sub|byte_offset|'
    r'wrapping_add|wrapping_sub|wrapping_offset|cast|cast_mut|cast_const|addr|with_addr|map_addr|is_null|read|'
    r'read_unaligned|read_volatile|offset_from|offset_from_unsigned|as_ref|len|is_aligned|expose_provenance)$',
    r'^core::ptr::NonNull(?:::<.*>)?::(new|new_unchecked|dangling|as_ptr|cast|add|sub|offset|byte_add|read|as_ref|len|'
    r'addr|with_addr|slice_from_raw_parts|without_provenance|from_ref|from_mut|offset_from|offset_from_unsigned|'
    r'as_non_null_ptr|as_mut_ptr|is_aligned|as_uninit_ref|eq)$',
    r'^<core::ptr::NonNull<.*> as core::(clone::Clone|cmp::PartialEq|convert::From<.*>)>::(clone|eq|from)$',
    r'^core::slice::(raw::)?from_raw_parts$',
    r'^core::slice::<impl \[.*\]>::(len|is_empty|as_ptr|iter|first|last|get|get_unchecked|split_at|'
    r'split_first|contains|as_ptr_range|chunks|windows)$',
    r'^<core::slice::Iter<.*> as core::(iter::Iterator|iter::DoubleEndedIterator|iter::ExactSizeIterator|clone::Clone)>::\w+$',
    r'^<\*(mut|const) \w+ as core::fmt::Pointer>::fmt$',
    r'^core::mem::(size_of|align_of|forget|needs_drop|size_of_val|align_of_val|discriminant)$',
    r'^core::mem::ManuallyDrop(?:::<.*>)?::(new|into_inner)$',
    r'^<core::mem::ManuallyDrop<.*> as core::ops::Deref>::deref$',
    r'^core::mem::MaybeUninit(?:::<.*>)?::(as_ptr|assume_init_ref|uninit|new)$',
    r'^core::option::Option(?:::<.*>)?::(is_some|is_none|unwrap|unwrap_unchecked|expect|as_ref|copied|cloned|map|ok_or|'
    r'unwrap_or|unwrap_or_else|is_some_and)$',
    r'^core::result::Result(?:::<.*>)?::(is_ok|is_err|map_err|ok|unwrap|expect)$',
    r'^core::cell::(Cell|UnsafeCell)(?:::<.*>)?::(get|new|as_ptr)$',
    r'^core::sync::atomic::Atomic\w*(?:::<.*>)?::(load|new|as_ptr)$',
    r'^core::hint::(assert_unchecked|unreachable_unchecked|black_box)$',
    r'^core::intrinsics::(assume|unlikely|likely|cold_path)$',
]


# Core functions that only move their arguments into their result, or call
# back closures given to them (followed separately).
CORE_PASS = [
    r'^<core::result::Result<.*> as core::ops::(Try|FromResidual<.*>)>::(branch|from_residual|from_output)$',
    r'^<core::option::Option<.*> as core::ops::(Try|FromResidual<.*>)>::(branch|from_residual|from_output)$',
    r'^core::result::Result::\w+$', r'^core::option::Option::\w+$',
    r'^core::fmt::(Formatter|DebugMap|DebugList|DebugSet|DebugStruct|DebugTuple)(::<.*>)?::\w+$',
    r'^core::arch::x86_64::_mm_(loadu_si128|cmpeq_epi8|movemask_epi8|set1_epi8)$',
]


# Condition 2 of the owner's acceptance (2026-12-09): functions that return
# an owned bitwise copy of memory reached through their pointer argument
# (index of that argument). A consuming use of such a value on a `&self` path
# (a move of it, its drop, or its return) is a (W) violation, not a copy.
READ_OUT = [
    (r'^core::ptr::(read|read_unaligned|read_volatile)$', 0),
    (r'^core::ptr::(const_ptr|mut_ptr)::<impl \*(const|mut) .*>::(read|read_unaligned|read_volatile)$', 0),
    (r'^core::ptr::NonNull(?:::<.*>)?::(read|read_unaligned|read_volatile)$', 0),
    (r'^core::mem::MaybeUninit(?:::<.*>)?::assume_init_read$', 0),
    (r'^core::mem::ManuallyDrop(?:::<.*>)?::take$', 0),
    (r'^core::mem::transmute_copy$', 0),
]
# Copies into a destination pointer: (pattern, source index, destination index).
COPY_INTO = [
    (r'^core::ptr::(copy|copy_nonoverlapping)$', 0, 1),
    (r'^core::intrinsics::(copy|copy_nonoverlapping)$', 0, 1),
    (r'^core::ptr::(const_ptr|mut_ptr)::<impl \*(const|mut) .*>::(copy_to|copy_to_nonoverlapping)$', 0, 1),
    (r'^core::ptr::NonNull(?:::<.*>)?::(copy_to|copy_to_nonoverlapping)$', 0, 1),
]
# The copy-witness exemption of condition 2 (owner, 2026-12-09): a read-out
# value written by one of these (value argument index 1) into a destination
# not reached from the shared object, with both the read and the write
# dominated by the `Some` arm of a `copy_witness()` of the read type.
EXEMPT_WRITES = [
    r'^core::ptr::(write|write_unaligned)$',
    r'^core::ptr::mut_ptr::<impl \*mut .*>::(write|write_unaligned)$',
    r'^core::ptr::NonNull(?:::<.*>)?::(write|write_unaligned)$',
]
WITNESS = re.compile(r'^<(.+) as (?:\w+::)*TryClone(?:<.*>)?>::copy_witness$')


def dominators(f):
    """Dominator sets of the blocks reachable from bb0."""
    if 0 not in f.succ:
        return {}
    reach, stack = {0}, [0]
    while stack:
        for n in f.succ.get(stack.pop(), ()):
            if n not in reach:
                reach.add(n)
                stack.append(n)
    preds = {n: {p for p in reach if n in f.succ.get(p, ())} for n in reach}
    dom = {n: set(reach) for n in reach}
    dom[0] = {0}
    changed = True
    while changed:
        changed = False
        for n in reach - {0}:
            new = {n} | set.intersection(*(dom[p] for p in preds[n])) if preds[n] else {n}
            if new != dom[n]:
                dom[n] = new
                changed = True
    return dom


def witness_guards(f):
    """(type, block) pairs: blocks entered only when `copy_witness()` of the
    type returned `Some` (through `is_some` or the discriminant)."""
    witness = {}
    for (dest, callee, args) in f.calls:
        m = WITNESS.match(strip_generics(callee)) or WITNESS.match(callee)
        d = LOCAL.fullmatch(dest.strip())
        if m and d:
            witness[int(d.group(1))] = m.group(1).strip()
    if not witness:
        return []
    for kind, dest, rhs in f.stmts:  # one level of moves
        d, r = LOCAL.fullmatch(dest.strip()), re.fullmatch(r'(?:move|copy) _(\d+)', rhs.strip())
        if kind == 'assign' and d and r and int(r.group(1)) in witness:
            witness.setdefault(int(d.group(1)), witness[int(r.group(1))])
    refs = {}
    flags = {}  # local -> (type, value meaning Some)
    for kind, dest, rhs in f.stmts:
        d = LOCAL.fullmatch(dest.strip())
        if kind != 'assign' or not d:
            continue
        r = re.fullmatch(r'&_(\d+)', rhs.strip())
        if r and int(r.group(1)) in witness:
            refs[int(d.group(1))] = witness[int(r.group(1))]
        r = re.fullmatch(r'discriminant\(_(\d+)\)', rhs.strip())
        if r and int(r.group(1)) in witness:
            flags[int(d.group(1))] = (witness[int(r.group(1))], '1')
    for (dest, callee, args) in f.calls:
        d = LOCAL.fullmatch(dest.strip())
        a = LOCAL.search(args[0]) if args else None
        if d and a and re.match(r'^core::option::Option::is_some$', strip_generics(callee)) and int(a.group(1)) in refs:
            flags[int(d.group(1))] = (refs[int(a.group(1))], 'true')
    out = []
    for bb, operand, arms, other in f.switches:
        m = re.fullmatch(r'(?:move|copy) _(\d+)', operand.strip())
        if not m or int(m.group(1)) not in flags:
            continue
        ty, some = flags[int(m.group(1))]
        if some == '1' and '1' in arms:
            out.append((ty, arms['1']))
        elif some == 'true' and set(arms) == {'0'} and other is not None:
            out.append((ty, other))
    return out


# Types without drop glue or ownership: a move of one is a copy.
NO_DROP_HEADS = ('core::ptr::NonNull', 'core::num::NonZero', 'core::mem::MaybeUninit', 'core::mem::ManuallyDrop',
                 'core::marker::PhantomData', 'core::alloc::Layout', 'core::alloc::layout::Layout',
                 'core::sync::atomic::Ordering', 'core::cmp::Ordering')
def module_path(src, root=ROOT):
    """`src/a/b.rs` and `src/a/b/mod.rs` -> `a::b`; `src/lib.rs` -> ``."""
    parts = list(Path(src).relative_to(Path(root) / 'src').with_suffix('').parts)
    if parts and parts[-1] in ('mod', 'lib'):
        parts = parts[:-1]
    return '::'.join(parts)


def copy_types(root=ROOT):
    """Full MIR paths of crate types that are `Copy` (derived or implemented) at
    the top level of their file's module. A type of an inline module, or one
    whose path cannot be formed this way, is not listed (it counts as owning)."""
    out = set()
    for src in (Path(root) / 'src').rglob('*.rs'):
        text = src.read_text()
        module = module_path(src, root)
        names = set()
        for m in re.finditer(r'#\[derive\(([^)]*)\)\]\s*(?:#\[[^\]]*\]\s*)*(?:pub(?:\([^)]*\))? )?(?:struct|enum) (\w+)', text):
            if re.search(r'\bCopy\b', m.group(1)):
                names.add(m.group(2))
        for m in re.finditer(r'impl(?:<[^>]*>)? (?:core::marker::)?Copy for (\w+)', text):
            names.add(m.group(1))
        out |= {(module + '::' + n) if module else n for n in names}
    return out


COPY_TYPES = copy_types()


def may_drop(t):
    """`t` can own a resource (strict: unknown types and type parameters can)."""
    t = t.strip()
    if not t or t in ('()', '!') or t.startswith(('&', '*', 'fn(')):
        return False
    if t in PRIMITIVES or t in PLAIN:
        return False
    if t.startswith(NO_DROP_HEADS):
        return False
    m = re.match(r'^core::option::Option<(.*)>$', t)
    if m:
        return may_drop(m.group(1))
    if t.startswith('(') and t.endswith(')'):
        return any(may_drop(x) for x in split_top(t[1:-1]))
    m = re.match(r'^\[(.*?)(; .*)?\]$', t)
    if m:
        return may_drop(m.group(1))
    head = re.match(r'^((?:\w+::)*(\w+))', t)
    if head and head.group(1) in COPY_TYPES:
        return False
    return True


def latent(t):
    """`t` carries ownership bits: it may own a resource, or it is a
    `MaybeUninit`/`ManuallyDrop` (or a tuple, array or `Option`) of such a type,
    which can be unwrapped into an owning value."""
    t = t.strip()
    m = re.match(r'^core::mem::(?:maybe_uninit::)?(?:MaybeUninit|ManuallyDrop)<(.*)>$', t) or \
        re.match(r'^core::mem::(?:manually_drop::)?ManuallyDrop<(.*)>$', t) or re.match(r'^core::option::Option<(.*)>$', t)
    if m:
        return latent(m.group(1))
    if t.startswith('(') and t.endswith(')'):
        return any(latent(x) for x in split_top(t[1:-1]))
    m = re.match(r'^\[(.*?)(; .*)?\]$', t)
    if m:
        return latent(m.group(1))
    return may_drop(t)


# Condition 1 of the owner's acceptance (2026-12-09): the host target and at
# least these targets; a target that is not run or fails to produce MIR is
# printed with the rows as unverified.
HOST = 'x86_64-unknown-linux-gnu'
TARGETS = [HOST, 'aarch64-unknown-linux-gnu', 'x86_64-pc-windows-msvc', 'aarch64-apple-darwin']


class MirError(Exception):
    pass


def build_mir(root=ROOT, out=None, target=None):
    out = Path(out or (ROOT / 'target/verification/mir'))
    out.mkdir(parents=True, exist_ok=True)
    suffix = '' if target in (None, HOST) else '-' + target
    mir = out / ('jzap%s.mir' % suffix)
    cmd = ['cargo', 'rustc', '--lib', '--locked', '--offline', '--target-dir', str(Path(root) / 'target/mir-check'),
           '--manifest-path', str(Path(root) / 'Cargo.toml')]
    if target is not None:
        cmd += ['--target', target]
    cmd += ['--', *FLAGS]
    env = dict(__import__('os').environ, RUSTUP_TOOLCHAIN=TOOLCHAIN)
    log = out / ('build%s.log' % suffix)
    with mir.open('w') as f, log.open('w') as lf:
        r = subprocess.run(cmd, cwd=root, stdout=f, stderr=lf, env=env)
    if r.returncode != 0 or mir.stat().st_size == 0:
        raise MirError('exit %d: %s' % (r.returncode, log.read_text()[-600:]))
    version = subprocess.run(['rustc', '+' + TOOLCHAIN, '--version'], capture_output=True, text=True).stdout.strip()
    return mir, dict(toolchain=TOOLCHAIN, rustc=version, target=target or HOST, command=cmd)


def split_top(text, sep=','):
    out, depth, cur = [], 0, ''
    for k, ch in enumerate(text):
        if ch in '<([{':
            depth += 1
        elif ch in '>)]}' and not (ch == '>' and k and text[k - 1] == '-'):
            depth -= 1
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ''
            continue
        cur += ch
    if cur.strip():
        out.append(cur)
    return [x.strip() for x in out]


def strip_generics(path):
    """`a::B::<K, V>::f::<T>` -> `a::B::f`; keeps `<X as Y>` groups at the start
    and `<impl *mut T>` segments."""
    out, depth, i = '', 0, 0
    while i < len(path):
        if path.startswith('::<', i) and depth == 0 and not path.startswith('::<impl ', i):
            d, j = 0, i + 2
            while j < len(path):
                if path[j] == '<':
                    d += 1
                elif path[j] == '>' and path[j - 1] != '-':
                    d -= 1
                    if d == 0:
                        break
                j += 1
            i = j + 1
            continue
        out += path[i]
        i += 1
    return out


class Function:
    __slots__ = ('name', 'params', 'ret', 'types', 'stmts', 'calls', 'drops', 'self_type', 'block', 'fname',
                 'stmt_bb', 'call_bb', 'drop_bb', 'succ', 'switches')

    def __init__(self, name):
        self.name = name
        self.params = []
        self.ret = ''
        self.types = {}
        self.stmts = []
        self.calls = []
        self.drops = []
        self.self_type = None
        # Basic blocks: the block of each statement, call and drop (parallel
        # lists), the successors of each block, and `switchInt` terminators
        # (block, operand, {value: target}, otherwise).
        self.stmt_bb = []
        self.call_bb = []
        self.drop_bb = []
        self.succ = {}
        self.switches = []


HEADER = re.compile(r'^fn (.*?)\((.*)\) -> (.*) \{$')
LET = re.compile(r'^\s+let (?:mut )?_(\d+): (.*);$')
CALL = re.compile(r'^\s+(.+?) = (.+?) -> (?:\[|unwind|return|bb|goto)')
DROP = re.compile(r'^\s+drop\((.*)\) -> ')
ASSIGN = re.compile(r'^\s+(.+?) = (.+);$')
COPY = re.compile(r'^\s+copy_nonoverlapping\(dst = (.*?), src = (.*?), count = (.*)\);$')
LOCAL = re.compile(r'_(\d+)\b')
BLOCK = re.compile(r'^\s+bb(\d+)(?: \(cleanup\))?: \{$')
SWITCH = re.compile(r'^\s+switchInt\((.*)\) -> \[(.*)\];$')


def parse(text):
    functions = []
    current = None
    bb = None
    for line in text.split('\n'):
        if line.startswith('fn '):
            m = HEADER.match(line)
            if not m:
                current = None
                continue
            current = Function(m.group(1))
            bb = None
            params = split_top(m.group(2))
            for i, p in enumerate(params):
                name, _, ty = p.partition(': ')
                current.types[int(name[1:])] = ty
                current.params.append(int(name[1:]))
            current.ret = m.group(3)
            current.types[0] = m.group(3)
            functions.append(current)
            continue
        if current is None:
            continue
        if line == '}':
            current = None
            continue
        m = BLOCK.match(line)
        if m:
            bb = int(m.group(1))
            current.succ.setdefault(bb, set())
            continue
        if ' -> ' in line and bb is not None:
            current.succ[bb].update(int(x) for x in re.findall(r'\bbb(\d+)\b', line.split(' -> ', 1)[1]))
            m = SWITCH.match(line)
            if m:
                arms, other = {}, None
                for arm in split_top(m.group(2)):
                    k, _, v = arm.partition(': ')
                    if k == 'otherwise':
                        other = int(v[2:])
                    else:
                        arms[k] = int(v[2:])
                current.switches.append((bb, m.group(1), arms, other))
                continue
        m = LET.match(line)
        if m:
            current.types[int(m.group(1))] = m.group(2)
            continue
        m = DROP.match(line)
        if m:
            current.drops.append(m.group(1))
            current.drop_bb.append(bb)
            continue
        m = COPY.match(line)
        if m:
            current.stmts.append(('copy', m.group(1), m.group(2) + ' ' + m.group(3)))
            current.stmt_bb.append(bb)
            continue
        if ' -> ' in line and '(' in line and ' = ' in line and not line.strip().startswith('debug'):
            m = CALL.match(line)
            if m:
                dest, call = m.group(1), m.group(2)
                callee, args = split_call(call)
                if callee is not None:
                    current.calls.append((dest, callee, args))
                    current.call_bb.append(bb)
                    continue
        m = ASSIGN.match(line)
        if m and not line.strip().startswith(('debug', 'let', 'scope', 'StorageLive', 'StorageDead')):
            current.stmts.append(('assign', m.group(1), m.group(2)))
            current.stmt_bb.append(bb)
    return functions


def split_call(call):
    """`path::f::<T>(a, b)` -> (`path::f::<T>`, ['a', 'b']); None when not a call."""
    if not call.endswith(')'):
        return None, None
    depth = 0
    for i in range(len(call) - 1, -1, -1):
        ch = call[i]
        if ch == ')':
            depth += 1
        elif ch == '(':
            depth -= 1
            if depth == 0:
                return call[:i].strip(), split_top(call[i + 1:-1])
    return None, None


class Checker:
    def __init__(self, functions, census):
        self.functions = functions
        self.by_name = {}
        for f in functions:
            self.by_name.setdefault(f.name, []).append(f)
        self.structs = {}
        for s in census['structs']:
            self.structs.setdefault(s['name'], s)
        import shared_writes
        self.model = shared_writes.Model(census)
        self.impls = {(i['file'], i['line']): i for i in census['impls']}
        # Impl blocks: the self type path from any method with a `self` receiver.
        self.blocks = {}
        for f in functions:
            m = re.match(r'^(.*)::<impl at (src/[^:]+):(\d+):\d+: \d+:\d+>::(\w+)$', f.name)
            if not m:
                continue
            key = (m.group(2), int(m.group(3)))
            f.block = key
            f.fname = m.group(4)
            if f.params and f.params[0] == 1:
                t = self.type_path(f.types[1])
                if t:
                    self.blocks.setdefault(key, set()).add(t)
        # Crate traits whose implementations are all in the crate (a sealed supertrait).
        self.sealed = set()
        for src in (ROOT / 'src').rglob('*.rs'):
            for m in re.finditer(r'pub(?:\([^)]*\))? trait (\w+)[^{;]*\bSealed\b', src.read_text()):
                if m.group(1) != 'Sealed':
                    self.sealed.add(m.group(1))
        self.closures = {}
        for f in functions:
            if f.params and 1 in f.types and f.types[1].lstrip('&mut ').startswith('{closure@'):
                span = re.search(r'\{closure@[^}]*\}', f.types[1]).group(0)
                self.closures[span] = f

    @staticmethod
    def type_path(t):
        t = re.sub(r"^&(?:'\w+ )?(?:mut )?", '', t.strip())
        m = re.match(r'^((?:\w+::)*\w+)(?:<|$)', t)
        return m.group(1) if m and '::' in m.group(1) else None

    def carries(self, t):
        t = re.sub(r'core::marker::PhantomData<.*?>', '', t)
        if any(x in t for x in ('*const', '*mut', '&', 'NonNull', '{closure', 'dyn ', 'fn(')):
            return True
        for ident in re.findall(r'(?:\w+::)*(\w+)', t):
            if ident in PRIMITIVES or ident in PLAIN:
                continue
            if ident in self.structs:
                if self.model.carries(ident):
                    return True
                continue
            if ident in ('core', 'alloc', 'std', 'Option', 'Result', 'Checked', 'Capacity', 'Span', 'Count'):
                continue
            # A type parameter or an unknown type: assume it can carry one.
            return True
        return False

    def resolve(self, f, callee):
        """Crate definitions for a printed callee, or [] when it is not a crate path, or None when unresolved."""
        path = strip_generics(callee)
        m = re.match(r'^<(.+) as (.+)>::(\w+)$', path)
        if m:
            self_ty, trait, name = strip_generics(m.group(1)), strip_generics(m.group(2)), m.group(3)
            if self_ty.startswith('{closure@'):
                return 'closure', self.closures.get(re.search(r'\{closure@[^}]*\}', m.group(1)).group(0))
            tp = self.type_path(self_ty)
            if self_ty.strip().startswith('(') and not trait.startswith('core::'):
                # Tuple impls (generated by a macro): matched by the receiver's
                # tuple arity.
                arity = len(split_top(self_ty.strip()[1:-1]))
                defs = []
                for g in self.functions:
                    if getattr(g, 'fname', None) != name or not g.params or g.params[0] != 1:
                        continue
                    r = re.sub(r"^&(?:'\w+ )?(?:mut )?", '', g.types[1].strip())
                    if r.startswith('(') and len(split_top(r[1:-1])) == arity:
                        defs.append(g)
                return ('crate', defs) if defs else ('unresolved', None)
            if re.match(r'^core::option::Option<&\w+>$', self_ty.strip()):
                return 'parameter', None
            if tp is None:
                bare = re.sub(r"^(&(?:'\w+ )?(?:mut )?)+", '', self_ty.strip())
                # A type parameter, a caller-supplied `impl Trait` argument, or a
                # slice/array of a type parameter (core's impl calls the
                # element's own trait code and writes nothing).
                if re.fullmatch(r'\w+', bare) or bare.startswith('impl ') or \
                        re.fullmatch(r'\[\w+(; \w+)?\]', bare):
                    return 'parameter', None
                return 'external', None
            if tp.startswith(('core::', 'alloc::', 'std::')):
                return 'external', None
            tlast = trait.split('::')[-1].split('<')[0]
            ref = 'mut' if re.match(r"^&(?:'\w+ )?mut ", self_ty.strip()) else 'ref' if self_ty.strip().startswith('&') else 'value'

            def form(s):
                return 'mut' if re.match(r"^&(?:'\w+)?mut", s) else 'ref' if s.startswith('&') else 'value'
            defs = [g for g in self.functions if getattr(g, 'fname', None) == name and tp in self.blocks.get(g.block, ())
                    and self.impls.get(g.block, {}).get('trait', '').split('<')[0].split('::')[-1] == tlast
                    and form(self.impls[g.block]['self']) == ref]
            return ('crate', defs) if defs else ('unresolved', None)
        if path.startswith(('core::', 'alloc::', 'std::')):
            return 'external', None
        m = re.match(r'^(.*)::<impl (.+)>::(\w+)$', path)
        if m and not m.group(2).startswith('at '):
            tp = self.type_path(m.group(2))
            defs = [g for g in self.functions if getattr(g, 'fname', None) == m.group(3)
                    and tp in self.blocks.get(getattr(g, 'block', None), ())]
            return ('crate', defs) if defs else ('unresolved', None)
        if path in self.by_name:
            return 'crate', self.by_name[path]
        head, _, name = path.rpartition('::')
        defs = [g for g in self.functions if getattr(g, 'fname', None) == name and head in self.blocks.get(g.block, ())]
        if defs:
            return 'crate', defs
        # An impl block without a receiver method: match the census self type head.
        last = head.split('::')[-1]
        defs = [g for g in self.functions if getattr(g, 'fname', None) == name and g.block in self.impls
                and self.impls[g.block]['self'].split('<')[0].split('::')[-1] == last
                and self.impls[g.block]['trait'] == '' and not self.blocks.get(g.block)]
        if defs:
            return 'crate', defs
        return 'unresolved', None

    @staticmethod
    def core_write(path):
        p = strip_generics(path)
        for pattern, idx in CORE_WRITES:
            if re.match(pattern, p) or re.match(pattern, path):
                return idx
        return None

    @staticmethod
    def core_read(path):
        p = strip_generics(path)
        return any(re.match(pattern, p) or re.match(pattern, path) for pattern in CORE_READS)

    # --- taint kinds -----------------------------------------------------
    # ROOT: a reference to (or value of) a crate struct that holds a raw
    # pointer, reached from the shared receiver; its non-pointer fields are
    # not taint sources. DERIVED: a value derived from a raw pointer field
    # (a raw pointer, `NonNull`, a reference into the pointed-to memory, or a
    # value that can hold one).

    def carries_raw(self, t):
        t = re.sub(r'core::marker::PhantomData<.*?>', '', t)
        if any(x in t for x in ('*const', '*mut', 'NonNull', '{closure')):
            return True
        return any(n in self.structs and self.model.carries(n, raw_only=True)
                   for n in re.findall(r'(?:\w+::)*(\w+)', t))

    def kind_of(self, f, text, kinds):
        """The taint kinds of the locals mentioned in `text`."""
        return {kinds[int(x)] for x in LOCAL.findall(text) if int(x) in kinds}

    def ref_struct(self, t):
        """`t` is a reference to a crate struct that holds a raw pointer."""
        if not t.strip().startswith('&'):
            return False
        tp = self.type_path(t)
        return bool(tp) and tp.split('::')[-1] in self.structs and self.model.carries(tp.split('::')[-1], raw_only=True)

    def raw_value(self, t):
        bare = re.sub(r'^core::option::Option<(.*)>$', r'\1', t.strip())
        return bare.startswith(('*const', '*mut', 'core::ptr::NonNull'))

    def dest_kind(self, f, local, sources, rhs):
        """Kind of a local assigned from a value of the given source kinds."""
        t = f.types.get(local, '').strip()
        if not sources:
            return None
        # A pointer laundered through an integer: transmutes and provenance
        # casts give INT; arithmetic on an INT stays INT; INT cast or
        # transmuted back to a pointer is PTR.
        if INTEGER.match(t) and (any(c in rhs for c in PROVENANCE_CASTS) and sources & {'PTR', 'ROOT', 'INT'}
                                 or 'INT' in sources and re.match(r'^(Add|Sub|Mul|BitAnd|BitOr|BitXor|Rem|Div|Shl|Shr)'
                                                                  r'(WithOverflow|Unchecked)?\(|^copy |^move ', rhs.strip())):
            return 'INT'
        if 'INT' in sources and (t.startswith('*') or self.raw_value(t)):
            return 'PTR'
        sources = sources - {'INT'}
        if not sources or not self.carries(t):
            return None
        borrow_of_local = re.fullmatch(r'&(?:mut )?(?:_\d+|\(\(\*_\d+\)\.\d+: .*\)|\(_\d+\.\d+: .*\))', rhs.strip())
        if 'PTR' in sources:
            if t.startswith(('&', '*')) or self.raw_value(t):
                return 'PTR'
            return 'HOLDER'
        if 'ROOT' in sources:
            if self.ref_struct(t):
                return 'ROOT'
            if self.raw_value(t):
                return 'PTR'
            if t.startswith('&'):
                return None  # a reference to a field without a raw pointer
            return 'HOLDER' if self.carries_raw(t) or t.startswith('{closure') else None
        # HOLDER: a local that holds copies.
        if borrow_of_local:
            return 'HOLDER'
        if self.raw_value(t):
            return 'PTR'
        if self.ref_struct(t):
            return 'ROOT'
        if t.startswith('&'):
            return 'PTR'
        return 'HOLDER'

    def read_out(self, f, kinds):
        """Condition 2: values read out of memory reached through a tainted
        pointer (a read call, a copy of a dereference, a copy into a local),
        and every consuming use of one (a move, a drop, a return)."""
        hot = ('PTR', 'ROOT')
        out = {}

        def base(text):
            m = re.match(r'^\(*_(\d+)\b', text.strip())
            return int(m.group(1)) if m else None

        def tainted(text):
            return bool(self.kind_of(f, text, kinds) & set(hot))

        # Pointers to locals: `_d = &raw mut _k`, `&mut _k`, casts of such.
        target = {}
        for kind, dest, rhs in f.stmts:
            d = LOCAL.fullmatch(dest.strip())
            if kind != 'assign' or not d:
                continue
            m = re.fullmatch(r'&(?:raw )?(?:mut |const )?_(\d+)', rhs.strip())
            if m:
                target[int(d.group(1))] = int(m.group(1))
        for _ in range(4):
            for kind, dest, rhs in f.stmts:
                d = LOCAL.fullmatch(dest.strip())
                m = re.fullmatch(r'(?:copy|move) _(\d+)(?: as .*)?', rhs.strip())
                if kind == 'assign' and d and m and int(m.group(1)) in target:
                    target.setdefault(int(d.group(1)), target[int(m.group(1))])
        def operands(text):
            """(local, type) of each `move`/`copy` operand: the type of the
            outermost projection (`((_4.1: ManuallyDrop<T>).0: T)` is a `T`),
            else the local's own type."""
            for m in re.finditer(r'(?:move|copy) ', text):
                i = m.end()
                if text.startswith('_', i):
                    l = re.match(r'_(\d+)\b', text[i:])
                    if l:
                        yield int(l.group(1)), f.types.get(int(l.group(1)), '')
                    continue
                if not text.startswith('(', i):
                    continue
                depth, j = 0, i
                while j < len(text):
                    if text[j] in '(<[':
                        depth += 1
                    elif text[j] in ')>]' and not (text[j] == '>' and text[j - 1] == '-'):
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                token = text[i:j + 1]
                l = re.search(r'_(\d+)\b', token)
                if not l:
                    continue
                inner, depth, cut = token[1:-1], 0, None
                for k, ch in enumerate(inner):
                    if ch in '(<[':
                        depth += 1
                    elif ch in ')>]' and not (ch == '>' and k and inner[k - 1] == '-'):
                        depth -= 1
                    elif depth == 0 and inner.startswith(': ', k):
                        cut = k
                t = inner[cut + 2:] if cut is not None else f.types.get(int(l.group(1)), '')
                yield int(l.group(1)), t

        origin = {}  # read-out local -> block of its read
        for (dest, callee, args), bb in zip(f.calls, f.call_bb):
            path = strip_generics(callee)
            for pattern, i in READ_OUT:
                if (re.match(pattern, path) or re.match(pattern, callee)) and i < len(args) and tainted(args[i]):
                    b = base(dest)
                    if b is not None:
                        out[b] = 'read call ' + path
                        origin[b] = bb
            for pattern, si, di in COPY_INTO:
                if (re.match(pattern, path) or re.match(pattern, callee)) and di < len(args) and tainted(args[si]):
                    d = LOCAL.search(args[di])
                    if d and int(d.group(1)) in target:
                        out[target[int(d.group(1))]] = 'copy into a local ' + path
        changed = True
        while changed:
            changed = False
            for (kind, dest, rhs), bb in zip(f.stmts, f.stmt_bb):
                if kind != 'assign':
                    continue
                b = base(dest)
                if b is None or b in out:
                    continue
                r = rhs.strip()
                # Only memory behind the pointer (PTR): a field of the shared
                # object itself (ROOT) is not memory reached through it.
                if re.match(r'^(?:copy|move) \(+\*_\d+', r) and any(kinds.get(int(x)) == 'PTR' for x in
                                                                    re.findall(r'\(\*_(\d+)', r)):
                    out[b] = 'copy of a dereference'
                    origin[b] = bb
                    changed = True
                elif any(x in out and latent(t) for x, t in operands(r)):
                    # A value made from a read-out value that carries
                    # ownership bits (a move, a copy, a field, a cast or an
                    # aggregate of it) is read out too.
                    src = next(x for x, t in operands(r) if x in out and latent(t))
                    out[b] = 'derived from ' + out[src]
                    origin[b] = origin.get(src, bb)
                    changed = True
            # The result of a call given a read-out value by value (for
            # example `MaybeUninit::assume_init`, `ManuallyDrop::into_inner`,
            # `transmute`) is read out too.
            for (dest, callee, args), bb in zip(f.calls, f.call_bb):
                b = base(dest)
                if b is None or b in out:
                    continue
                srcs = [x for a in args for x, t in operands(a.strip()) if x in out and latent(t)
                        and re.match(r'^(?:copy|move) ', a.strip())]
                if srcs:
                    out[b] = 'result of %s on %s' % (strip_generics(callee), out[srcs[0]])
                    origin[b] = origin.get(srcs[0], bb)
                    changed = True
        if not out:
            return []
        findings = []
        guards = witness_guards(f)
        dom = dominators(f) if guards else {}

        def exempt(x, bb, callee, args, index):
            """The copy-witness exemption: the value argument of a raw write
            into a destination not reached from the shared object, the read
            and the write both inside the `Some` arm of a witness of the
            read type."""
            path = strip_generics(callee)
            if index != 1 or not any(re.match(p, path) or re.match(p, callee) for p in EXEMPT_WRITES):
                return None
            if self.kind_of(f, args[0], kinds):
                return None
            ty = f.types.get(x, '').strip()
            for gty, g in guards:
                if gty == ty and x in origin and g in dom.get(origin[x], ()) and g in dom.get(bb, ()):
                    return 'bb%d' % g
            return None

        def consumed(text, where, bb=None, callee=None, args=None):
            # Optimized MIR prints a value's last use as `copy _x` too; a
            # `copy` of a value that may own a resource is that move.
            for x, t in operands(text):
                if x not in out:
                    continue
                if may_drop(t):
                    index = None
                    if args is not None:
                        index = next((i for i, a in enumerate(args) if re.fullmatch(r'(?:move|copy) _%d' % x, a.strip())), None)
                    g = exempt(x, bb, callee, args, index) if callee is not None else None
                    if g:
                        findings.append(('exempt', 'copy-witness: bitwise read written into exclusive storage (' + where + ')',
                                         '_%d: %s from %s; guard %s' % (x, f.types.get(x, '').strip(), out[x], g)))
                        continue
                    findings.append(('violation', 'consumes a read-out value (' + where + ')',
                                     '_%d: %s from %s' % (x, f.types.get(x, '').strip(), out[x])))
        for (kind, dest, rhs), bb in zip(f.stmts, f.stmt_bb):
            if kind == 'assign':
                consumed(rhs, 'move', bb)
        for (dest, callee, args), bb in zip(f.calls, f.call_bb):
            consumed(', '.join(args), 'argument of ' + strip_generics(callee), bb, callee, args)
            b = base(dest)
            if dest.strip() == '_0' and b in out and may_drop(f.types.get(0, '')):
                findings.append(('violation', 'returns a read-out value', '_0 from ' + out[b]))
        for place in f.drops:
            b = base(place)
            if b in out:
                m = re.search(r': ([^)]*)\)$', place.strip())
                if may_drop(m.group(1) if m else f.types.get(b, '')):
                    findings.append(('violation', 'drops a read-out value', place + ' from ' + out[b]))
        return findings

    def methods_of(self, type_path, passed):
        """Trait methods of a crate type that core can call on a value passed
        as `passed` (its MIR type): only trait impls, and only receivers the
        value allows (`&T`: `&self`; `&mut T`: `&self`, `&mut self`; `T`: any)."""
        p = passed.strip()
        allowed = ('&',) if re.match(r"^&(?:'\w+ )?(?!mut )", p) else ('&', '&mut') if p.startswith('&') else None
        out = []
        for g in self.functions:
            if type_path not in self.blocks.get(getattr(g, 'block', None), ()):
                continue
            if not self.impls.get(g.block, {}).get('trait'):
                continue
            if not g.params or g.params[0] != 1:
                continue
            r = g.types[1].strip()
            kind = '&mut' if re.match(r"^&(?:'\w+ )?mut ", r) else '&' if r.startswith('&') else 'value'
            if allowed is None or kind in allowed:
                out.append(g)
        return out

    def analyse(self, f, params, subst, summaries, record):
        """Taint kinds of f's locals for tainted params {index: kind}; returns
        (kinds, findings, calls to follow)."""
        kinds = dict(params)
        sub = dict(subst)
        dyn_source = {}
        follow = []
        for kind, dest, rhs in f.stmts:
            if kind == 'assign' and ' as &dyn ' in rhs or (kind == 'assign' and ' as &mut dyn ' in rhs):
                d = LOCAL.match(dest.strip())
                s = LOCAL.search(rhs)
                if d and s:
                    dyn_source[int(d.group(1))] = f.types.get(int(s.group(1)), '')
        changed = True
        while changed:
            changed = False
            for kind, dest, rhs in f.stmts:
                if kind != 'assign':
                    continue
                d = LOCAL.fullmatch(dest.strip())
                if not d:
                    continue
                k = self.dest_kind(f, int(d.group(1)), self.kind_of(f, rhs, kinds), rhs)
                if k and RANK[k] > RANK.get(kinds.get(int(d.group(1))), 0):
                    kinds[int(d.group(1))] = k
                    changed = True
            for dest, callee, args in f.calls:
                d = LOCAL.fullmatch(dest.strip())
                if not d:
                    continue
                src = self.kind_of(f, ' '.join(args), kinds)
                if not src:
                    continue
                resolved = summaries.get((f.name, dest, callee), 'unknown')
                if re.search(r'::(expose_provenance|addr)$', strip_generics(callee)) and src & {'PTR', 'ROOT'}:
                    k = 'INT' if INTEGER.match(f.types.get(int(d.group(1)), '').strip()) else None
                    if k and RANK[k] > RANK.get(kinds.get(int(d.group(1))), 0):
                        kinds[int(d.group(1))] = k
                        changed = True
                    continue
                k = self.dest_kind(f, int(d.group(1)), ({resolved} if resolved else set()) if resolved != 'unknown' else src, '')
                if k and RANK[k] > RANK.get(kinds.get(int(d.group(1))), 0):
                    kinds[int(d.group(1))] = k
                    changed = True
        findings = []
        if not record:
            return kinds, findings, follow
        findings.extend(self.read_out(f, kinds))

        def through(place, kinds_ok=('PTR', 'ROOT')):
            return any(kinds.get(int(x)) in kinds_ok for x in re.findall(r'\(\*_(\d+)', place))

        for kind, dest, rhs in f.stmts:
            if kind == 'assign':
                if through(dest):
                    findings.append(('violation', 'store through', dest))
                if re.match(r'^&mut ', rhs) and through(rhs):
                    findings.append(('violation', '&mut through', rhs))
            elif kind == 'copy' and self.kind_of(f, dest, kinds) & {'PTR', 'ROOT'}:
                findings.append(('violation', 'copy_nonoverlapping', dest))
        for place in f.drops:
            if through(place):
                findings.append(('violation', 'drop through', place))
        for dest, callee, args in f.calls:
            hot = {i: self.kind_of(f, a, kinds) for i, a in enumerate(args)}
            hot = {i: max(k, key=RANK.get) for i, k in hot.items() if k}
            if hot and all(k == 'INT' for k in hot.values()) and not re.search(
                    r'(with_exposed_provenance|transmute|from_exposed)', callee):
                # An exposed address handed on as a number; only the casts and
                # functions above turn it back into a pointer.
                kind0, defs0 = self.resolve(f, callee)
                if kind0 != 'crate':
                    continue
            path = strip_generics(callee)
            # Closures given as arguments substitute the callee's type parameters.
            closure_args = {}
            for i, a in enumerate(args):
                m = LOCAL.search(a)
                if m:
                    cl = re.search(r'\{closure@[^}]*\}', f.types.get(int(m.group(1)), ''))
                    if cl:
                        closure_args[i] = cl.group(0)
            if not hot:
                continue
            idx = self.core_write(callee)
            if idx is not None:
                if any(i in hot and hot[i] in ('PTR', 'ROOT') for i in idx):
                    findings.append(('violation', 'call ' + path, ', '.join(args)))
                continue
            if path == 'core::mem::drop':
                # Drops an owned value of the caller. A value read out of the
                # memory is condition 2 (`read_out`): its move here is a
                # violation recorded there.
                continue
            # Closure arguments of any external call are called back with the payload.
            for i, a in enumerate(args):
                m = LOCAL.search(a)
                if m:
                    cl = re.search(r'\{closure@[^}]*\}', f.types.get(int(m.group(1)), ''))
                    if cl and self.closures.get(cl.group(0)):
                        g = self.closures[cl.group(0)]
                        follow.append((g, ({p: 'PTR' for p in g.params[1:] if self.carries(g.types.get(p, ''))} | {g.params[0]: 'HOLDER'}) if g.params else {}, ()))
            if self.core_read(callee) or any(re.match(p, path) for p in CORE_PASS):
                continue
            m = re.match(r'^<(.+) as core::ops::(FnOnce|FnMut|Fn)<.*>>::call(_once|_mut)?$', callee)
            if m and m.group(1).strip() in sub:
                g = self.closures.get(sub[m.group(1).strip()])
                if g is None:
                    findings.append(('unresolved', 'closure ' + sub[m.group(1).strip()], callee))
                else:
                    follow.append((g, {p: 'PTR' for p in g.params[1:] if self.carries(g.types.get(p, ''))} | {g.params[0]: hot.get(0, 'HOLDER')}, ()))
                continue
            kind, defs = self.resolve(f, callee)
            if kind == 'closure':
                if defs is None:
                    findings.append(('unresolved', 'closure', callee))
                else:
                    follow.append((defs, {p: 'PTR' for p in defs.params[1:] if self.carries(defs.types.get(p, ''))} | {defs.params[0]: hot.get(0, 'HOLDER')}, ()))
                continue
            if kind == 'parameter':
                # A crate trait called on a type parameter: every crate impl of
                # the method is followed; only a trait users can implement also
                # hands the value to user code.
                tm = re.match(r'^<.+ as ((?:\w+::)*(\w+))(?:<.*>)?>::(\w+)$', path)
                crate_trait = tm and not tm.group(1).startswith(('core::', 'alloc::', 'std::'))
                if crate_trait and tm.group(2) in self.sealed:
                    impls = [g for g in self.functions if getattr(g, 'fname', None) == tm.group(3)
                             and self.impls.get(g.block, {}).get('trait', '').split('<')[0].split('::')[-1] == tm.group(2)]
                    for g in impls:
                        ps = {g.params[i]: k for i, k in hot.items() if i < len(g.params)}
                        follow.append((g, ps, ()))
                    if tm.group(2) in self.sealed:
                        continue
                findings.append(('parameter-code', path, ', '.join(args[i] for i in hot)))
                continue
            if kind == 'crate':
                for g in defs:
                    ps, new_sub = {}, []
                    for i, k in hot.items():
                        if i < len(g.params):
                            ps[g.params[i]] = k
                    for i, cl in closure_args.items():
                        if i < len(g.params):
                            gt = g.types.get(g.params[i], '').strip()
                            if re.fullmatch(r'\w+', gt) or gt.startswith('impl '):
                                new_sub.append((gt, cl))
                    follow.append((g, ps, tuple(sorted(new_sub))))
                continue
            # A default method of a core trait on a crate type, or a core
            # function given a crate value: core calls back only that type's
            # trait methods; follow every method of the type.
            crate_values = []
            for i in hot:
                local = LOCAL.search(args[i])
                t = f.types.get(int(local.group(1)), '') if local else ''
                if int(local.group(1)) in dyn_source if local else False:
                    t = dyn_source[int(local.group(1))]
                tp = self.type_path(t)
                crate_values.append((tp, t) if tp and not tp.startswith(('core::', 'alloc::', 'std::')) else None)
                if tp is None:
                    bare = re.sub(r"^&(?:'\w+ )?(?:mut )?", '', t.strip())
                    if re.fullmatch(r'\w+', bare) or bare.startswith('impl '):
                        crate_values[-1] = ('param:' + bare, t)
            m = re.match(r'^<(.+) as (core::[\w:]+)(<.*>)?>::(\w+)$', path) or \
                re.match(r'^<(.+) as (core::[\w:]+)(<.*>)?>::(\w+)$', callee)
            if m and self.type_path(m.group(1)) and not self.type_path(m.group(1)).startswith(('core::', 'alloc::')):
                # A default method of a core trait: the receiver is passed as
                # the first argument's own type (`&T`, `&mut T` or `T`).
                a0 = LOCAL.search(args[0]) if args else None
                passed = f.types.get(int(a0.group(1)), m.group(1)) if a0 else m.group(1)
                crate_values = [(self.type_path(m.group(1)), passed)] + [c for c in crate_values[1:] if c]
            if crate_values and all(c is not None for c in crate_values):
                for c, passed in crate_values:
                    if c.startswith('param:'):
                        findings.append(('parameter-code', path + ' (value of ' + c[6:] + ')', ', '.join(args)))
                        continue
                    for g in self.methods_of(c, passed):
                        k0 = 'HOLDER' if not passed.strip().startswith('&') else max(hot.values(), key=RANK.get)
                        follow.append((g, {g.params[0]: k0} if g.params else {}, ()))
                continue
            findings.append(('unresolved', kind + ' ' + path, ', '.join(args[i] for i in hot)))
        return kinds, findings, follow

    def run(self, entry_type):
        entries = [f for f in self.functions if f.params and f.params[0] == 1
                   and re.match(r"^&(?:'\w+ )?" + re.escape(entry_type) + r'(<|$)', f.types[1])]
        summaries = {}
        returns = {}
        for _ in range(8):
            findings, seen, queue = [], {}, [(f, {1: 'ROOT'}, (), (f.name,)) for f in entries]
            stable = True
            while queue:
                f, params, subst, path = queue.pop()
                key = (id(f), tuple(sorted(params.items())), subst)
                if key in seen:
                    continue
                seen[key] = True
                kinds, found, follow = self.analyse(f, params, subst, summaries, True)
                for kind, op, text in found:
                    findings.append(dict(kind=kind, op=op, function=f.name, text=text, path=path))
                ret = kinds.get(0)
                if returns.get(key) != ret:
                    returns[key] = ret
                    stable = False
                for g, ps, sub in follow:
                    queue.append((g, ps, sub, path + (g.name,)))
                # Call summaries: the return kind of each followed crate callee.
                for dest, callee, args in f.calls:
                    kind, defs = self.resolve(f, callee) if not self.core_read(callee) else ('external', None)
                    if kind != 'crate':
                        continue
                    best = None
                    for g in defs:
                        for k2, r in returns.items():
                            if k2[0] == id(g) and r and RANK[r] > RANK.get(best, 0):
                                best = r
                    old = summaries.get((f.name, dest, callee), 'unknown')
                    if best != old and not (old == 'unknown' and best is None and False):
                        summaries[(f.name, dest, callee)] = best
                        if old != 'unknown':
                            stable = False
            if stable:
                break
        return dict(entries=len(entries), contexts=len(seen), findings=findings)


def check(types, root=ROOT, mir=None, census=None, target=None):
    import shared_writes
    meta = {}
    if mir is None:
        mir, meta = build_mir(root, target=target)
    functions = parse(Path(mir).read_text())
    census = census if census is not None else shared_writes.census(root)
    checker = Checker(functions, census)
    out = dict(meta=meta, functions=len(functions), types={})
    for t in types:
        r = checker.run(t)
        kinds = {}
        for x in r['findings']:
            kinds.setdefault(x['kind'], []).append(x)
        out['types'][t] = dict(entries=r['entries'], contexts=r['contexts'],
                               counts={k: len(v) for k, v in kinds.items()},
                               passes=r['entries'] > 0 and not kinds.get('violation') and not kinds.get('unresolved'),
                               findings=r['findings'])
    return out


# Deliberate product defects in a scratch copy, each a write through the raw
# pointer reached from a `&self` method (or a call the tables cannot resolve);
# each must make its type fail. (name, type, file, old text, new text).
CONTROLS = [
    ('hash-direct-write', 'collections::hash_map::HashMap', 'src/collections/hash_map.rs',
     '    pub fn len(&self) -> usize {\n        self.table.len.get()',
     '    pub fn len(&self) -> usize {\n        unsafe { self.table.ctrl.as_ptr().write(0) };\n        self.table.len.get()'),
    ('hash-helper-write', 'collections::hash_map::HashMap', 'src/collections/hash_map.rs',
     '    pub fn capacity(&self) -> usize {\n        self.table.capacity()',
     '    pub fn capacity(&self) -> usize {\n        poke(self.table.ctrl);\n        self.table.capacity()'),
    ('hash-unresolved-call', 'collections::hash_map::HashMap', 'src/collections/hash_map.rs',
     '    pub fn is_empty(&self) -> bool {\n        self.len() == 0',
     '    pub fn is_empty(&self) -> bool {\n        let _ = core::ptr::addr_eq(self.table.ctrl.as_ptr(), self.table.ctrl.as_ptr());\n        self.len() == 0'),
    ('hash-integer-round-trip', 'collections::hash_map::HashMap', 'src/collections/hash_map.rs',
     '    pub fn len(&self) -> usize {\n        self.table.len.get()',
     '    pub fn len(&self) -> usize {\n        let a: usize = unsafe { core::mem::transmute(self.table.ctrl) };\n        unsafe { (a as *mut u8).write(0) };\n        self.table.len.get()'),
    ('iter-direct-write', 'collections::hash_map::iter::Iter', 'src/collections/hash_map/iter.rs',
     '    fn size_hint(&self) -> (usize, Option<usize>) {\n        let n = self.scan.remaining.get();\n        (n, Some(n))\n    }\n}\nimpl<\'a, K, V> Iterator for IterMut',
     '    fn size_hint(&self) -> (usize, Option<usize>) {\n        unsafe { self.scan.ctrl.as_ptr().write(0) };\n        let n = self.scan.remaining.get();\n        (n, Some(n))\n    }\n}\nimpl<\'a, K, V> Iterator for IterMut'),
    ('vec-direct-write', 'vec::Vec', 'src/vec.rs',
     '    pub fn capacity(&self) -> usize {\n        self.cap.get()',
     '    pub fn capacity(&self) -> usize {\n        unsafe { self.ptr.as_ptr().cast::<u8>().write(0) };\n        self.cap.get()'),
    ('vec-closure-write', 'vec::Vec', 'src/vec.rs',
     '    pub fn is_empty(&self) -> bool {\n        self.len.get() == 0',
     '    pub fn is_empty(&self) -> bool {\n        let f = || unsafe { core::ptr::write_bytes(self.ptr.as_ptr(), 0, 1) };\n        f();\n        self.len.get() == 0'),
    ('deque-helper-drop', 'deque::VecDeque', 'src/deque.rs',
     '    pub fn len(&self) -> usize {\n        self.len.get()',
     '    pub fn len(&self) -> usize {\n        drop_at(self.ptr);\n        self.len.get()'),
    ('box-direct-write', 'boxed::Box', 'src/boxed.rs',
     '    fn deref(&self) -> &T {\n        unsafe { self.ptr.as_ref() }',
     '    fn deref(&self) -> &T {\n        unsafe { core::ptr::write_bytes(self.ptr.as_ptr().cast::<u8>(), 0, 1) };\n        unsafe { self.ptr.as_ref() }'),
    # Condition 2: a value read out of the memory and then consumed.
    ('vec-read-drop', 'vec::Vec', 'src/vec.rs',
     '    pub fn len(&self) -> usize {\n        self.len.get()',
     '    pub fn len(&self) -> usize {\n        let x = unsafe { self.ptr.as_ptr().read() };\n        core::mem::drop(x);\n        self.len.get()'),
    ('deque-read-scope-drop', 'deque::VecDeque', 'src/deque.rs',
     '    pub fn is_empty(&self) -> bool {\n        self.len() == 0',
     '    pub fn is_empty(&self) -> bool {\n        let _x = unsafe { core::ptr::read(self.ptr.as_ptr()) };\n        self.len() == 0'),
    # Coordinator review of a324865: a value read through a no-drop wrapper
    # and unwrapped, and a non-Copy crate type named like a Copy one.
    ('vec-maybeuninit-assume-init', 'vec::Vec', 'src/vec.rs',
     '    pub fn len(&self) -> usize {\n        self.len.get()',
     '    pub fn len(&self) -> usize {\n        let x = unsafe { self.ptr.as_ptr().cast::<core::mem::MaybeUninit<T>>().read().assume_init() };\n'
     '        core::mem::drop(x);\n        self.len.get()'),
    ('vec-manuallydrop-into-inner', 'vec::Vec', 'src/vec.rs',
     '    pub fn len(&self) -> usize {\n        self.len.get()',
     '    pub fn len(&self) -> usize {\n        let x = core::mem::ManuallyDrop::into_inner(unsafe { self.ptr.as_ptr().cast::<core::mem::ManuallyDrop<T>>().read() });\n'
     '        core::mem::drop(x);\n        self.len.get()'),
    ('vec-copy-name-collision', 'vec::Vec', 'src/vec.rs',
     '    pub fn len(&self) -> usize {\n        self.len.get()',
     '    pub fn len(&self) -> usize {\n        let x = unsafe { self.ptr.as_ptr().cast::<Cursor>().read() };\n'
     '        core::mem::drop(x);\n        self.len.get()'),
    # The copy-witness exemption does not extend: the same read and write
    # into exclusive storage without the witness guard, and a drop of the
    # value read inside the guard.
    ('box-unguarded-read-write', 'boxed::Box', 'src/boxed.rs',
     '    fn deref(&self) -> &T {\n        unsafe { self.ptr.as_ref() }',
     '    fn deref(&self) -> &T {\n        let mut slot = core::mem::MaybeUninit::<T>::uninit();\n'
     '        unsafe { slot.as_mut_ptr().write(self.ptr.as_ptr().read()) };\n        unsafe { self.ptr.as_ref() }'),
    ('box-guarded-read-drop', 'boxed::Box', 'src/boxed.rs',
     '            unsafe { ptr.as_ptr().write(self.ptr.as_ptr().read()) };',
     '            unsafe { ptr.as_ptr().write(self.ptr.as_ptr().read()) };\n'
     '            core::mem::drop(unsafe { self.ptr.as_ptr().read() });'),
]
# Helper functions appended to a file for the helper controls.
HELPERS = {
    'vec-copy-name-collision': ('src/vec.rs',
                                '\npub(crate) struct Cursor(u8);\nimpl Drop for Cursor {\n    fn drop(&mut self) {\n        self.0 = 0;\n    }\n}\n'),
    'hash-helper-write': ('src/collections/hash_map.rs',
                          '\nfn poke(p: core::ptr::NonNull<u8>) {\n    unsafe { p.as_ptr().write(0) }\n}\n'),
    'deque-helper-drop': ('src/deque.rs',
                          '\nfn drop_at<T>(p: core::ptr::NonNull<T>) {\n    unsafe { core::ptr::drop_in_place(p.as_ptr()) }\n}\n'),
}


def controls(names=None):
    import shutil
    import shared_writes
    import tempfile
    rows = []
    # Detection is a violation or unresolved call that the unchanged source
    # does not have (a type that already fails is not detected trivially).
    base = check(sorted({c[1] for c in CONTROLS}))

    def key(x):
        # Positions and local numbers shift with the patch; compare without them.
        norm = lambda t: re.sub(r'_\d+', '_', re.sub(r':\d+:\d+: \d+:\d+', '', t))
        return x['kind'], norm(x['op']), norm(x['function']), norm(x['text'])

    def keys(v):
        return {key(x) for x in v['findings'] if x['kind'] in ('violation', 'unresolved')}
    for name, typ, file, old, new in CONTROLS:
        if names and name not in names:
            continue
        tmp = Path(tempfile.mkdtemp(prefix='jzap-mir-control-'))
        try:
            for part in ('src', 'examples'):
                shutil.copytree(ROOT / part, tmp / part)
            for part in ('Cargo.toml', 'Cargo.lock'):
                shutil.copyfile(ROOT / part, tmp / part)
            path = tmp / file
            text = path.read_text()
            assert text.count(old) == 1, ('control text not unique', name)
            text = text.replace(old, new)
            if name in HELPERS:
                text += HELPERS[name][1]
            path.write_text(text)
            mir, meta = build_mir(tmp, tmp / 'out')
            out = check([typ], root=tmp, mir=mir, census=shared_writes.census(tmp))
            v = out['types'][typ]
            known = keys(base['types'][typ])
            hits = [x for x in v['findings'] if x['kind'] in ('violation', 'unresolved')
                    and key(x) not in known]
            rows.append(dict(control=name, type=typ, detected=not v['passes'] and bool(hits), findings=len(hits),
                             first=(hits[0]['kind'] + ' ' + hits[0]['op'] + ' in ' + hits[0]['function'][-80:]) if hits else None))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return rows


HASH = ['collections::hash_map::HashMap', 'collections::hash_map::iter::Iter', 'collections::hash_map::iter::IterMut',
        'collections::hash_map::iter::IntoIter', 'collections::hash_map::iter::Drain',
        'collections::hash_map::iter::ExtractIf']


OWNED = ['vec::Vec', 'boxed::Box', 'deque::VecDeque', 'boxed::slice::IntoIter']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--types', nargs='*', default=HASH + OWNED)
    parser.add_argument('--mir', help='host MIR already built (skips the host build)')
    parser.add_argument('--targets', nargs='*', default=TARGETS)
    parser.add_argument('--controls', action='store_true')
    args = parser.parse_args()
    out = dict(targets={})
    for target in TARGETS:
        if target not in args.targets:
            out['targets'][target] = dict(status='unverified', reason='not run')
            continue
        try:
            mir = args.mir if (target == HOST and args.mir) else None
            r = check(args.types, mir=mir, target=target)
        except MirError as e:
            out['targets'][target] = dict(status='unverified', reason='no MIR: ' + str(e))
            continue
        r['status'] = 'run'
        out['targets'][target] = r
    if args.controls:
        out['controls'] = controls()
        out['controls_detected'] = all(c['detected'] for c in out['controls'])
        for c in out['controls']:
            print('control', c['control'], 'detected' if c['detected'] else 'MISSED', c['first'])
    dest = ROOT / 'target/verification/mir/summary.json'
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1) + '\n')
    for target, res in out['targets'].items():
        if res['status'] != 'run':
            print('target', target, 'UNVERIFIED', '(' + res['reason'][:200] + ')')
            for t in args.types:
                print('   ', t, 'unverified on', target)
            continue
        print('target', target, 'functions', res['functions'])
        for t, v in res['types'].items():
            print('   ', t, 'entries', v['entries'], 'contexts', v['contexts'], v['counts'],
                  'PASS' if v['passes'] else 'FAIL')
            shown = set()
            for x in v['findings']:
                k = (x['kind'], x['op'], x['function'])
                if k in shown or x['kind'] == 'parameter-code':
                    continue
                shown.add(k)
                print('       ', x['kind'], x['op'], '|', x['function'][-90:], '|', x['text'][:80])


if __name__ == '__main__':
    main()
