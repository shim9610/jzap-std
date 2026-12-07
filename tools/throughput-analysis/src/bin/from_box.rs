//! Equal-work long-interval Box -> shared-owner conversion benchmark.
//!
//! Every timed call creates the source `std::boxed::Box` with the same method on
//! both sides, converts it and drops the shared owner. Box creation cannot leave
//! the timed region without a per-epoch timer stop or a pre-built box pool, both
//! of which would change the allocator pattern; it is therefore timed on both
//! sides. jzap adopts the std box with the allocation-free `Box::from_std`.
#[cfg(feature = "shared-memory")]
#[path = "../string_memory.rs"]
mod memory;
use jzap::budget::{Budget, ConcurrentBudget, ConcurrentMemoryBudget, MemoryBudget};
use std::{any::Any, hint::black_box, time::Instant};

const SHAPES: [&str; 7] = [
    "u64", "array8", "slice1", "slice8", "slice64", "str", "dyn",
];
type Data = [u64; 8];
struct Case {
    word: u64,
    data: Data,
    slice: Vec<u64>,
    text: String,
}
struct Context {
    local: MemoryBudget,
    concurrent: ConcurrentMemoryBudget,
}
impl Context {
    fn new() -> Self {
        Self {
            local: MemoryBudget::new(usize::MAX),
            concurrent: ConcurrentMemoryBudget::new(usize::MAX),
        }
    }
    fn empty(&self) {
        assert_eq!(
            (
                self.local.occupied(),
                self.local.reserved(),
                self.concurrent.used()
            ),
            (0, 0, 0)
        );
    }
}
fn next(seed: &mut u64) -> u64 {
    *seed = seed.wrapping_add(0x9e3779b97f4a7c15);
    let mut n = *seed;
    n = (n ^ (n >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    n = (n ^ (n >> 27)).wrapping_mul(0x94d049bb133111eb);
    n ^ (n >> 31)
}
/// 64 cases per seed. Slice tasks use the task's fixed length; str lengths are
/// 0, 1, 64 and logarithmic random sizes up to 64 bytes (ASCII, so byte = char).
fn corpus(seed: u64, slice_len: usize) -> Vec<Case> {
    let mut rng = seed;
    let mut out = Vec::new();
    for i in 0..64 {
        let text_len = match i {
            0 => 0,
            1 => 1,
            2 => 64,
            _ => {
                let e = next(&mut rng) as u32 % 7;
                ((1usize << e) + (next(&mut rng) as usize % (1usize << e))).min(64)
            }
        };
        out.push(Case {
            word: next(&mut rng),
            data: std::array::from_fn(|_| next(&mut rng)),
            slice: (0..slice_len).map(|_| next(&mut rng)).collect(),
            text: (0..text_len)
                .map(|_| char::from(b'a' + (next(&mut rng) % 26) as u8))
                .collect(),
        });
    }
    for i in (1..out.len()).rev() {
        let j = next(&mut rng) as usize % (i + 1);
        out.swap(i, j);
    }
    out
}
/// One payload shape: how the std source box is made and how a result is checked.
trait Shape {
    type Payload: ?Sized;
    fn make(case: &Case) -> Box<Self::Payload>;
    fn matches(value: &Self::Payload, case: &Case) -> bool;
    fn bytes(case: &Case) -> usize;
}
struct Word;
impl Shape for Word {
    type Payload = u64;
    #[inline(always)]
    fn make(c: &Case) -> Box<u64> {
        Box::new(c.word)
    }
    fn matches(v: &u64, c: &Case) -> bool {
        *v == c.word
    }
    fn bytes(_: &Case) -> usize {
        8
    }
}
struct Array;
impl Shape for Array {
    type Payload = Data;
    #[inline(always)]
    fn make(c: &Case) -> Box<Data> {
        Box::new(c.data)
    }
    fn matches(v: &Data, c: &Case) -> bool {
        *v == c.data
    }
    fn bytes(_: &Case) -> usize {
        64
    }
}
struct Slice;
impl Shape for Slice {
    type Payload = [u64];
    #[inline(always)]
    fn make(c: &Case) -> Box<[u64]> {
        Box::from(c.slice.as_slice())
    }
    fn matches(v: &[u64], c: &Case) -> bool {
        v == c.slice.as_slice()
    }
    fn bytes(c: &Case) -> usize {
        c.slice.len() * 8
    }
}
struct Text;
impl Shape for Text {
    type Payload = str;
    #[inline(always)]
    fn make(c: &Case) -> Box<str> {
        Box::from(c.text.as_str())
    }
    fn matches(v: &str, c: &Case) -> bool {
        v == c.text
    }
    fn bytes(c: &Case) -> usize {
        c.text.len()
    }
}
struct DynLocal;
impl Shape for DynLocal {
    type Payload = dyn Any;
    #[inline(always)]
    fn make(c: &Case) -> Box<dyn Any> {
        Box::new(c.data)
    }
    fn matches(v: &dyn Any, c: &Case) -> bool {
        v.downcast_ref::<Data>() == Some(&c.data)
    }
    fn bytes(_: &Case) -> usize {
        64
    }
}
struct DynShared;
impl Shape for DynShared {
    type Payload = dyn Any + Send + Sync;
    #[inline(always)]
    fn make(c: &Case) -> Box<dyn Any + Send + Sync> {
        Box::new(c.data)
    }
    fn matches(v: &(dyn Any + Send + Sync), c: &Case) -> bool {
        v.downcast_ref::<Data>() == Some(&c.data)
    }
    fn bytes(_: &Case) -> usize {
        64
    }
}
/// One conversion: std `From<Box<T>>`, jzap `try_from_box_in` (default unmetered
/// policy) or jzap `try_from_box_with` into a budgeted owner.
trait Convert<'a, S: Shape> {
    type Owner: AsRef<S::Payload>;
    fn convert(b: Box<S::Payload>, c: &'a Context) -> Self::Owner;
}
macro_rules! conversions {
    ($shape:ty) => {
        impl<'a> Convert<'a, $shape> for StdRc {
            type Owner = std::rc::Rc<<$shape as Shape>::Payload>;
            #[inline(always)]
            fn convert(b: Box<<$shape as Shape>::Payload>, _: &'a Context) -> Self::Owner {
                std::rc::Rc::from(b)
            }
        }
        impl<'a> Convert<'a, $shape> for StdArc {
            type Owner = std::sync::Arc<<$shape as Shape>::Payload>;
            #[inline(always)]
            fn convert(b: Box<<$shape as Shape>::Payload>, _: &'a Context) -> Self::Owner {
                std::sync::Arc::from(b)
            }
        }
        impl<'a> Convert<'a, $shape> for JRc {
            type Owner = jzap::rc::Rc<<$shape as Shape>::Payload>;
            #[inline(always)]
            fn convert(b: Box<<$shape as Shape>::Payload>, _: &'a Context) -> Self::Owner {
                jzap::rc::Rc::try_from_box_in(jzap::boxed::Box::from_std(b))
                    .ok()
                    .unwrap()
            }
        }
        impl<'a> Convert<'a, $shape> for JArc {
            type Owner = jzap::sync::Arc<<$shape as Shape>::Payload>;
            #[inline(always)]
            fn convert(b: Box<<$shape as Shape>::Payload>, _: &'a Context) -> Self::Owner {
                jzap::sync::Arc::try_from_box_in(jzap::boxed::Box::from_std(b))
                    .ok()
                    .unwrap()
            }
        }
        impl<'a> Convert<'a, $shape> for JRcLocal {
            type Owner = jzap::rc::Rc<<$shape as Shape>::Payload, Budget<'a>>;
            #[inline(always)]
            fn convert(b: Box<<$shape as Shape>::Payload>, c: &'a Context) -> Self::Owner {
                jzap::rc::Rc::try_from_box_with(
                    jzap::boxed::Box::from_std(b),
                    Budget::Limited(&c.local),
                )
                .ok()
                .unwrap()
            }
        }
        impl<'a> Convert<'a, $shape> for JArcLocal {
            type Owner = jzap::sync::Arc<<$shape as Shape>::Payload, Budget<'a>>;
            #[inline(always)]
            fn convert(b: Box<<$shape as Shape>::Payload>, c: &'a Context) -> Self::Owner {
                jzap::sync::Arc::try_from_box_with(
                    jzap::boxed::Box::from_std(b),
                    Budget::Limited(&c.local),
                )
                .ok()
                .unwrap()
            }
        }
        impl<'a> Convert<'a, $shape> for JRcConcurrent {
            type Owner = jzap::rc::Rc<<$shape as Shape>::Payload, ConcurrentBudget<'a>>;
            #[inline(always)]
            fn convert(b: Box<<$shape as Shape>::Payload>, c: &'a Context) -> Self::Owner {
                jzap::rc::Rc::try_from_box_with(
                    jzap::boxed::Box::from_std(b),
                    ConcurrentBudget(&c.concurrent),
                )
                .ok()
                .unwrap()
            }
        }
        impl<'a> Convert<'a, $shape> for JArcConcurrent {
            type Owner = jzap::sync::Arc<<$shape as Shape>::Payload, ConcurrentBudget<'a>>;
            #[inline(always)]
            fn convert(b: Box<<$shape as Shape>::Payload>, c: &'a Context) -> Self::Owner {
                jzap::sync::Arc::try_from_box_with(
                    jzap::boxed::Box::from_std(b),
                    ConcurrentBudget(&c.concurrent),
                )
                .ok()
                .unwrap()
            }
        }
    };
}
struct StdRc;
struct StdArc;
struct JRc;
struct JArc;
struct JRcLocal;
struct JArcLocal;
struct JRcConcurrent;
struct JArcConcurrent;
conversions!(Word);
conversions!(Array);
conversions!(Slice);
conversions!(Text);
conversions!(DynLocal);
conversions!(DynShared);
#[inline(never)]
fn epochs<'a, S: Shape, K: Convert<'a, S>>(cases: &[Case], c: &'a Context, n: u64) {
    for _ in 0..n {
        for case in cases {
            black_box(K::convert(S::make(black_box(case)), c));
        }
    }
}
fn run<'a, S: Shape, K: Convert<'a, S>>(cases: &[Case], c: &'a Context, n: u64) -> f64 {
    for case in cases {
        let owner = K::convert(S::make(case), c);
        assert!(S::matches(owner.as_ref(), case));
    }
    c.empty();
    epochs::<S, K>(cases, c, 2);
    let start = Instant::now();
    epochs::<S, K>(cases, c, n);
    let seconds = start.elapsed().as_secs_f64();
    c.empty();
    seconds
}
macro_rules! labels {
    ($call:ident, $family:expr, $label:expr, $shape:ty, $($arg:expr),*) => {
        match ($family, $label) {
            ("rc", "std") => $call::<$shape, StdRc>($($arg),*),
            ("arc", "std") => $call::<$shape, StdArc>($($arg),*),
            ("rc", "unlimited") => $call::<$shape, JRc>($($arg),*),
            ("arc", "unlimited") => $call::<$shape, JArc>($($arg),*),
            ("rc", "local") => $call::<$shape, JRcLocal>($($arg),*),
            ("arc", "local") => $call::<$shape, JArcLocal>($($arg),*),
            ("rc", "concurrent") => $call::<$shape, JRcConcurrent>($($arg),*),
            ("arc", "concurrent") => $call::<$shape, JArcConcurrent>($($arg),*),
            _ => panic!("invalid family/label"),
        }
    };
}
macro_rules! shapes {
    ($call:ident, $family:expr, $label:expr, $shape:expr, $($arg:expr),*) => {
        match ($family, $shape) {
            (_, "u64") => labels!($call, $family, $label, Word, $($arg),*),
            (_, "array8") => labels!($call, $family, $label, Array, $($arg),*),
            (_, "slice1" | "slice8" | "slice64") => labels!($call, $family, $label, Slice, $($arg),*),
            (_, "str") => labels!($call, $family, $label, Text, $($arg),*),
            ("rc", "dyn") => labels!($call, $family, $label, DynLocal, $($arg),*),
            ("arc", "dyn") => labels!($call, $family, $label, DynShared, $($arg),*),
            _ => panic!("invalid shape"),
        }
    };
}
fn slice_len(shape: &str) -> usize {
    match shape {
        "slice1" => 1,
        "slice8" => 8,
        "slice64" => 64,
        _ => 0,
    }
}
fn payload_bytes(shape: &str, case: &Case) -> usize {
    match shape {
        "u64" => Word::bytes(case),
        "array8" | "dyn" => Array::bytes(case),
        "str" => Text::bytes(case),
        _ => Slice::bytes(case),
    }
}
#[cfg(feature = "shared-memory")]
fn memory_rows<'a, S: Shape, K: Convert<'a, S>>(
    cases: &[Case],
    c: &'a Context,
    task: &str,
    label: &str,
) {
    for (index, case) in cases.iter().enumerate() {
        memory::start();
        let owner = K::convert(S::make(case), c);
        let held = memory::snapshot();
        assert!(S::matches(owner.as_ref(), case));
        drop(owner);
        let end = memory::stop();
        assert_eq!((end.live, end.actual), (0, 0));
        c.empty();
        println!(
            "{{\"task\":\"{task}\",\"label\":\"{label}\",\"case\":{index},\"input_bytes\":{},\"calls\":{},\"held_bytes\":{},\"peak_bytes\":{},\"held_actual\":{},\"peak_actual\":{},\"handle_bytes\":{}}}",
            S::bytes(case),
            held.calls,
            held.live,
            held.peak,
            held.actual,
            held.actual_peak,
            std::mem::size_of::<K::Owner>()
        );
    }
}
#[cfg(feature = "shared-memory")]
fn all_memory() {
    let c = Context::new();
    for family in ["rc", "arc"] {
        for shape in SHAPES {
            let cases = corpus(617, slice_len(shape));
            let task = format!("{family}_from_box_{shape}");
            for label in ["std", "unlimited", "local", "concurrent"] {
                shapes!(memory_rows, family, label, shape, &cases, &c, &task, label);
            }
        }
    }
}
fn main() {
    let args: Vec<_> = std::env::args().collect();
    #[cfg(feature = "shared-memory")]
    if args.len() == 2 && args[1] == "memory" {
        all_memory();
        return;
    }
    if args.len() == 2 && args[1] == "describe" {
        println!(
            "{{\"operation_unit\":\"one complete call: std Box creation from the prepared case (same method on both sides), Box-to-shared conversion and drop of the shared owner; jzap adopts the std box with Box::from_std\",\"inputs\":\"64 shuffled cases per seed; u64, [u64;8], [u64] of fixed length 1/8/64, str of 0/1/64 and logarithmic random ASCII lengths up to 64 bytes, and [u64;8] behind dyn Any (Rc) or dyn Any + Send + Sync (Arc); unlimited uses try_from_box_in, local/concurrent use try_from_box_with into a Budget/ConcurrentBudget owner\"}}"
        );
        return;
    }
    if args.len() == 2 && args[1] == "tasks" {
        println!(
            "{}",
            ["rc", "arc"]
                .iter()
                .flat_map(|f| SHAPES.map(|s| format!("{f}_from_box_{s}")))
                .collect::<Vec<_>>()
                .join(",")
        );
        return;
    }
    assert_eq!(args.len(), 6);
    let label = args[1].as_str();
    let (family, shape) = args[2].split_once("_from_box_").unwrap();
    assert!(SHAPES.contains(&shape));
    let seed = args[3].parse().unwrap();
    let n: u64 = args[4].parse().unwrap();
    assert_eq!(args[5], "mixed");
    let cases = corpus(seed, slice_len(shape));
    let c = Context::new();
    let elapsed = shapes!(run, family, label, shape, &cases, &c, n);
    let bytes: Vec<usize> = cases.iter().map(|r| payload_bytes(shape, r)).collect();
    let mut digest = 0xcbf29ce484222325u64;
    for case in &cases {
        for b in [case.word]
            .iter()
            .chain(&case.data)
            .chain(&case.slice)
            .copied()
            .chain(case.text.bytes().map(u64::from))
        {
            digest = (digest ^ b).wrapping_mul(0x100000001b3);
        }
    }
    println!(
        "{{\"epochs\":{n},\"cases\":64,\"operations\":{},\"elements\":{},\"min_size\":{},\"max_size\":{},\"corpus_digest\":{digest},\"elapsed_seconds\":{elapsed}}}",
        n * 64,
        bytes.iter().sum::<usize>() as u64 * n,
        bytes.iter().min().unwrap(),
        bytes.iter().max().unwrap()
    );
}
