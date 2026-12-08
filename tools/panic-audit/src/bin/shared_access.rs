//! Verification-only census for the `&self` write check of the auto-trait
//! rows (issue #16, draft rule `auto-trait-shadow`, condition (W)).
//!
//! For every function outside proof-only items it records the receiver, the
//! parameters with their types, every operation that writes to memory a
//! pointer reaches (a raw write, a copy destination, a drop or free, a
//! mutable reference made from a place, an interior-mutability call) with the
//! roots of its destination, every call with the roots of its receiver and
//! arguments, and the roots of what the function returns. It also records
//! the structs, the type aliases and the `Clone`/`Copy` implementations, so
//! that the checker (`scripts/shared_writes.py`) can tell which types are
//! copies of a pointer.
//!
//! A root is where a value comes from inside one function: `self`,
//! `param:<name>`, `call:<id>` (the result of the recorded call `<id>`),
//! `closure:<name>` (a closure parameter) or `unknown:<name>`. Locals are
//! resolved flow-insensitively to the union of everything bound to the name.
//! Arithmetic, comparisons, ranges and literals have no root. This is a text
//! census of the pinned source, not of MIR: macros other than `addr_of!` and
//! `addr_of_mut!` are not expanded.
use quote::ToTokens;
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use syn::{
    spanned::Spanned,
    visit::{self, Visit},
};

type Roots = BTreeSet<String>;

fn proof_only(attrs: &[syn::Attribute]) -> bool {
    attrs.iter().any(|a| {
        a.path().is_ident("cfg")
            && match &a.meta {
                syn::Meta::List(m) => {
                    let t = m.tokens.to_string();
                    matches!(t.as_str(), "kani" | "test" | "verus_keep_ghost")
                        || t.starts_with("all (kani ,")
                        || t.starts_with("all (test ,")
                }
                _ => false,
            }
    })
}

// Writes whose destination is the receiver.
const RECEIVER_WRITES: &[&str] = &[
    "write",
    "write_unaligned",
    "write_volatile",
    "write_bytes",
    "drop_in_place",
    "copy_from",
    "copy_from_nonoverlapping",
    "as_mut",
    "get_unchecked_mut",
    "swap",
    "replace",
    // Interior mutability (`Cell`, `RefCell`, atomics).
    "set",
    "take",
    "update",
    "store",
    "fetch_add",
    "fetch_sub",
    "fetch_and",
    "fetch_nand",
    "fetch_or",
    "fetch_xor",
    "fetch_max",
    "fetch_min",
    "fetch_update",
    "compare_exchange",
    "compare_exchange_weak",
    "borrow_mut",
];
// Writes whose destination is argument 0 (method form).
const ARGUMENT_WRITES: &[&str] = &["copy_to", "copy_to_nonoverlapping"];
// Path calls by their last segment: the argument indices that are destinations.
fn path_write(name: &str) -> Option<&'static [usize]> {
    Some(match name {
        "write" | "write_unaligned" | "write_volatile" | "write_bytes" | "drop_in_place"
        | "replace" | "take" | "from_raw_parts_mut" | "dealloc" | "realloc" | "deallocate"
        | "reallocate" => &[0],
        "copy" | "copy_nonoverlapping" => &[1],
        "swap" | "swap_nonoverlapping" => &[0, 1],
        _ => return None,
    })
}

fn path_text(path: &syn::Path) -> String {
    path.segments
        .iter()
        .map(|s| s.ident.to_string())
        .collect::<Vec<_>>()
        .join("::")
}

fn pattern_names(pat: &syn::Pat, out: &mut Vec<String>) {
    match pat {
        syn::Pat::Ident(p) => {
            out.push(p.ident.to_string());
            if let Some((_, sub)) = &p.subpat {
                pattern_names(sub, out);
            }
        }
        syn::Pat::Tuple(p) => p.elems.iter().for_each(|e| pattern_names(e, out)),
        syn::Pat::TupleStruct(p) => p.elems.iter().for_each(|e| pattern_names(e, out)),
        syn::Pat::Struct(p) => p.fields.iter().for_each(|f| pattern_names(&f.pat, out)),
        syn::Pat::Reference(p) => pattern_names(&p.pat, out),
        syn::Pat::Slice(p) => p.elems.iter().for_each(|e| pattern_names(e, out)),
        syn::Pat::Or(p) => p.cases.iter().for_each(|e| pattern_names(e, out)),
        syn::Pat::Type(p) => pattern_names(&p.pat, out),
        syn::Pat::Paren(p) => pattern_names(&p.pat, out),
        _ => {}
    }
}

struct Function {
    params: BTreeMap<String, String>,
    // Names bound inside the body; a root `local:<name>` is resolved by the
    // checker from the recorded bindings.
    local_names: BTreeSet<String>,
    // (names, assigned field or empty, source expression) for every binding.
    bindings: Vec<(Vec<String>, String, syn::Expr)>,
    closure_params: BTreeSet<String>,
    declared: Vec<Value>,
    calls: BTreeMap<String, Value>,
    writes: Vec<Value>,
    returns: Roots,
}

impl Function {
    fn roots(&mut self, e: &syn::Expr, record: bool) -> Roots {
        use syn::Expr::*;
        match e {
            Path(p) if p.path.segments.len() == 1 && p.qself.is_none() => {
                let name = p.path.segments[0].ident.to_string();
                if name == "self" {
                    return ["self".to_owned()].into();
                }
                if self.closure_params.contains(&name) {
                    return [format!("closure:{name}")].into();
                }
                if self.local_names.contains(&name) {
                    return [format!("local:{name}")].into();
                }
                if self.params.contains_key(&name) {
                    return [format!("param:{name}")].into();
                }
                if name.chars().next().is_some_and(|c| c.is_uppercase()) {
                    return Roots::new();
                }
                [format!("unknown:{name}")].into()
            }
            Path(_) | Lit(_) | Range(_) | Binary(_) | Repeat(_) | Closure(_) | Continue(_)
            | Infer(_) => Roots::new(),
            // Field-sensitive: `self.table.ctrl` has the root
            // `self.table.ctrl`, `param:x.y` likewise; a call result keeps
            // its call root.
            Field(f) => {
                let member = match &f.member {
                    syn::Member::Named(n) => n.to_string(),
                    syn::Member::Unnamed(i) => i.index.to_string(),
                };
                self.roots(&f.base, record)
                    .into_iter()
                    .map(|r| {
                        if r.starts_with("call:") {
                            r
                        } else {
                            format!("{r}.{member}")
                        }
                    })
                    .collect()
            }
            Index(i) => self.roots(&i.expr, record),
            Paren(p) => self.roots(&p.expr, record),
            Group(g) => self.roots(&g.expr, record),
            Unary(u) => match u.op {
                syn::UnOp::Deref(_) => self.roots(&u.expr, record),
                _ => Roots::new(),
            },
            Reference(r) => self.roots(&r.expr, record),
            RawAddr(r) => self.roots(&r.expr, record),
            Cast(c) => self.roots(&c.expr, record),
            Try(t) => self.roots(&t.expr, record),
            Await(a) => self.roots(&a.base, record),
            Block(b) => self.tail(&b.block, record),
            Unsafe(u) => self.tail(&u.block, record),
            Const(c) => self.tail(&c.block, record),
            If(i) => {
                let mut r = self.tail(&i.then_branch, record);
                if let Some((_, e)) = &i.else_branch {
                    r.extend(self.roots(e, record));
                }
                r
            }
            Match(m) => {
                let mut r = Roots::new();
                for arm in &m.arms {
                    r.extend(self.roots(&arm.body, record));
                }
                r
            }
            Loop(l) => {
                let mut breaks = Breaks(Vec::new());
                breaks.visit_block(&l.body);
                let mut r = Roots::new();
                for b in breaks.0 {
                    r.extend(self.roots(&b, record));
                }
                r
            }
            Tuple(t) => t.elems.iter().flat_map(|e| self.roots(e, record)).collect(),
            Array(a) => a.elems.iter().flat_map(|e| self.roots(e, record)).collect(),
            Struct(s) => {
                // A struct literal is a pseudo-call `struct:<path>` whose
                // arguments are the fields by name, so the checker can keep
                // only the fields of pointer-carrying types.
                let mut fields = BTreeMap::new();
                for f in &s.fields {
                    let name = match &f.member {
                        syn::Member::Named(n) => n.to_string(),
                        syn::Member::Unnamed(i) => i.index.to_string(),
                    };
                    fields.insert(name, self.roots(&f.expr, record));
                }
                if let Some(rest) = &s.rest {
                    fields.insert("..".to_owned(), self.roots(rest, record));
                }
                let id = position(e.span());
                if record {
                    self.calls.insert(
                        id.clone(),
                        json!({"id":id,"kind":"struct",
                        "callee":path_text(&s.path),"line":e.span().start().line,
                        "receiver":Value::Null,"args":Vec::<Roots>::new(),"fields":fields}),
                    );
                }
                [format!("call:{id}")].into()
            }
            Call(c) => {
                let callee = match &*c.func {
                    Path(p) => path_text(&p.path),
                    other => other.to_token_stream().to_string(),
                };
                let args: Vec<Roots> = c.args.iter().map(|a| self.roots(a, record)).collect();
                let id = position(e.span());
                if record {
                    self.calls.insert(
                        id.clone(),
                        json!({"id":id,"kind":"path","callee":callee,
                        "line":c.span().start().line,"receiver":Value::Null,"args":args}),
                    );
                }
                [format!("call:{id}")].into()
            }
            MethodCall(m) => {
                let receiver = self.roots(&m.receiver, record);
                let args: Vec<Roots> = m.args.iter().map(|a| self.roots(a, record)).collect();
                let id = position(m.method.span());
                if record {
                    self.calls.insert(
                        id.clone(),
                        json!({"id":id,"kind":"method","callee":m.method.to_string(),
                        "line":m.method.span().start().line,"receiver":receiver,"args":args,
                        "chain":chain(&m.receiver)}),
                    );
                }
                [format!("call:{id}")].into()
            }
            Macro(m) => {
                let last = m
                    .mac
                    .path
                    .segments
                    .last()
                    .map(|s| s.ident.to_string())
                    .unwrap_or_default();
                if matches!(last.as_str(), "addr_of" | "addr_of_mut") {
                    if let Ok(inner) = syn::parse2::<syn::Expr>(m.mac.tokens.clone()) {
                        return self.roots(&inner, record);
                    }
                }
                Roots::new()
            }
            _ => Roots::new(),
        }
    }
    fn tail(&mut self, b: &syn::Block, record: bool) -> Roots {
        match b.stmts.last() {
            Some(syn::Stmt::Expr(e, None)) => self.roots(e, record),
            _ => Roots::new(),
        }
    }
}

struct Breaks(Vec<syn::Expr>);
impl<'a> Visit<'a> for Breaks {
    fn visit_expr_break(&mut self, n: &'a syn::ExprBreak) {
        if let Some(e) = &n.expr {
            self.0.push((**e).clone());
        }
    }
    fn visit_expr_closure(&mut self, _: &'a syn::ExprClosure) {}
    fn visit_item(&mut self, _: &'a syn::Item) {}
}

// Collect the bindings of a body (lets, for, if/while let, match arms,
// closure parameters, assignments to a local or to a field of one).
struct Collect<'f>(&'f mut Function);
impl<'a> Visit<'a> for Collect<'_> {
    fn visit_local(&mut self, n: &'a syn::Local) {
        let (pat, annotation) = match &n.pat {
            syn::Pat::Type(t) => (&*t.pat, Some(t.ty.to_token_stream().to_string())),
            other => (other, None),
        };
        if let syn::Pat::Ident(i) = pat {
            self.0
                .declared
                .push(json!({"name":i.ident.to_string(),"type":annotation,
                "init":n.init.as_ref().and_then(|init| chain(&init.expr))}));
        }
        if let Some(init) = &n.init {
            let mut names = Vec::new();
            pattern_names(&n.pat, &mut names);
            self.0.local_names.extend(names.iter().cloned());
            self.0
                .bindings
                .push((names, String::new(), (*init.expr).clone()));
        } else {
            let mut names = Vec::new();
            pattern_names(&n.pat, &mut names);
            self.0.local_names.extend(names);
        }
        visit::visit_local(self, n);
    }
    fn visit_expr_for_loop(&mut self, n: &'a syn::ExprForLoop) {
        let mut names = Vec::new();
        pattern_names(&n.pat, &mut names);
        self.0.local_names.extend(names.iter().cloned());
        self.0
            .bindings
            .push((names, String::new(), (*n.expr).clone()));
        visit::visit_expr_for_loop(self, n);
    }
    fn visit_expr_let(&mut self, n: &'a syn::ExprLet) {
        let mut names = Vec::new();
        pattern_names(&n.pat, &mut names);
        self.0.local_names.extend(names.iter().cloned());
        self.0
            .bindings
            .push((names, String::new(), (*n.expr).clone()));
        visit::visit_expr_let(self, n);
    }
    fn visit_expr_match(&mut self, n: &'a syn::ExprMatch) {
        for arm in &n.arms {
            let mut names = Vec::new();
            pattern_names(&arm.pat, &mut names);
            self.0.local_names.extend(names.iter().cloned());
            self.0
                .bindings
                .push((names, String::new(), (*n.expr).clone()));
        }
        visit::visit_expr_match(self, n);
    }
    fn visit_expr_closure(&mut self, n: &'a syn::ExprClosure) {
        for p in &n.inputs {
            let mut names = Vec::new();
            pattern_names(p, &mut names);
            self.0.closure_params.extend(names);
        }
        visit::visit_expr_closure(self, n);
    }
    fn visit_expr_assign(&mut self, n: &'a syn::ExprAssign) {
        // `x = e` binds the roots of `e` to `x`; `x.f = e` (or deeper) binds
        // them to `x` through its first field `f`.
        let mut left = &*n.left;
        let mut field = String::new();
        while let syn::Expr::Field(f) = left {
            field = match &f.member {
                syn::Member::Named(n) => n.to_string(),
                syn::Member::Unnamed(i) => i.index.to_string(),
            };
            left = &f.base;
        }
        if let syn::Expr::Path(p) = left {
            if p.path.segments.len() == 1 {
                let name = p.path.segments[0].ident.to_string();
                if name != "self" {
                    self.0
                        .bindings
                        .push((vec![name], field, (*n.right).clone()));
                }
            }
        }
        visit::visit_expr_assign(self, n);
    }
    fn visit_item(&mut self, _: &'a syn::Item) {}
}

// Record the calls, writes and returns of a body once the locals are resolved.
struct Record<'f>(&'f mut Function);
impl Record<'_> {
    fn write(&mut self, op: &str, line: usize, dest: Roots) {
        self.0.writes.push(json!({"op":op,"line":line,"dest":dest}));
    }
}
impl<'a> Visit<'a> for Record<'_> {
    fn visit_expr(&mut self, e: &'a syn::Expr) {
        use syn::Expr::*;
        let line = e.span().start().line;
        match e {
            Call(c) => {
                // Record the call (and its arguments' calls) once.
                let callee = match &*c.func {
                    Path(p) => path_text(&p.path),
                    other => other.to_token_stream().to_string(),
                };
                let last = callee.rsplit("::").next().unwrap_or("").to_owned();
                if let Some(indices) = path_write(&last) {
                    for &i in indices {
                        if let Some(a) = c.args.iter().nth(i) {
                            let d = self.0.roots(a, false);
                            self.write(&format!("call:{callee}"), line, d);
                        }
                    }
                }
                self.0.roots(e, true);
                // Closures and blocks inside the arguments still need a visit.
                for a in &c.args {
                    self.visit_expr(a);
                }
                return;
            }
            MethodCall(m) => {
                let name = m.method.to_string();
                if RECEIVER_WRITES.contains(&name.as_str()) {
                    let d = self.0.roots(&m.receiver, false);
                    self.write(&format!("method:{name}"), line, d);
                }
                if ARGUMENT_WRITES.contains(&name.as_str()) {
                    if let Some(a) = m.args.first() {
                        let d = self.0.roots(a, false);
                        self.write(&format!("method:{name}"), line, d);
                    }
                }
                self.0.roots(e, true);
                self.visit_expr(&m.receiver);
                for a in &m.args {
                    self.visit_expr(a);
                }
                return;
            }
            Reference(r) if r.mutability.is_some() => {
                if let Unary(u) = &*r.expr {
                    if matches!(u.op, syn::UnOp::Deref(_)) {
                        let d = self.0.roots(&u.expr, false);
                        self.write("mut-ref-of-deref", line, d);
                    }
                }
                if has_deref(&r.expr) {
                    let d = self.0.roots(&r.expr, false);
                    self.write("mut-ref-through-deref", line, d);
                }
            }
            Macro(m) => {
                let last = m
                    .mac
                    .path
                    .segments
                    .last()
                    .map(|s| s.ident.to_string())
                    .unwrap_or_default();
                if let Ok(inner) = syn::parse2::<syn::Expr>(m.mac.tokens.clone()) {
                    if matches!(last.as_str(), "addr_of" | "addr_of_mut") {
                        self.visit_expr(&inner);
                        return;
                    }
                }
            }
            Struct(_) => {
                self.0.roots(e, true);
            }
            Assign(a) => {
                if has_deref(&a.left) {
                    let d = self.0.roots(&a.left, false);
                    self.write("assign-through-deref", line, d);
                }
            }
            Binary(b) if is_compound(&b.op) => {
                if has_deref(&b.left) {
                    let d = self.0.roots(&b.left, false);
                    self.write("compound-through-deref", line, d);
                }
            }
            Return(r) => {
                if let Some(v) = &r.expr {
                    let d = self.0.roots(v, false);
                    self.0.returns.extend(d);
                }
            }
            _ => {}
        }
        visit::visit_expr(self, e);
    }
    fn visit_item(&mut self, _: &'a syn::Item) {}
}

fn is_compound(op: &syn::BinOp) -> bool {
    use syn::BinOp::*;
    matches!(
        op,
        AddAssign(_)
            | SubAssign(_)
            | MulAssign(_)
            | DivAssign(_)
            | RemAssign(_)
            | BitXorAssign(_)
            | BitAndAssign(_)
            | BitOrAssign(_)
            | ShlAssign(_)
            | ShrAssign(_)
    )
}

// The syntactic shape of a receiver: its base (`self`, a parameter, a local,
// a recorded call) and the fields read from it, with `?` marked, so that the
// checker can infer the receiver's type from struct fields and outputs.
fn chain(e: &syn::Expr) -> Option<Value> {
    use syn::Expr::*;
    match e {
        Path(p) if p.path.segments.len() == 1 && p.qself.is_none() => {
            Some(json!({"base":p.path.segments[0].ident.to_string(),"steps":Vec::<String>::new()}))
        }
        Field(f) => {
            let mut c = chain(&f.base)?;
            let name = match &f.member {
                syn::Member::Named(n) => n.to_string(),
                syn::Member::Unnamed(i) => i.index.to_string(),
            };
            c["steps"].as_array_mut()?.push(json!(name));
            Some(c)
        }
        Try(t) => {
            let mut c = chain(&t.expr)?;
            c["steps"].as_array_mut()?.push(json!("?"));
            Some(c)
        }
        Paren(p) => chain(&p.expr),
        Group(g) => chain(&g.expr),
        Reference(r) => chain(&r.expr),
        Unary(u) if matches!(u.op, syn::UnOp::Deref(_)) => chain(&u.expr),
        Call(_) | MethodCall(_) => {
            let span = match e {
                MethodCall(m) => m.method.span(),
                _ => e.span(),
            };
            Some(json!({"base":format!("call:{}", position(span)),"steps":Vec::<String>::new()}))
        }
        _ => None,
    }
}

fn position(span: proc_macro2::Span) -> String {
    format!("{}:{}", span.start().line, span.start().column)
}

fn has_deref(e: &syn::Expr) -> bool {
    match e {
        syn::Expr::Unary(u) => matches!(u.op, syn::UnOp::Deref(_)) || has_deref(&u.expr),
        syn::Expr::Field(f) => has_deref(&f.base),
        syn::Expr::Index(i) => has_deref(&i.expr),
        syn::Expr::Paren(p) => has_deref(&p.expr),
        _ => false,
    }
}

struct Census {
    file: String,
    context: String,
    trait_: String,
    // Type parameter names of the enclosing impl.
    generics: Vec<String>,
    rows: Vec<Value>,
    structs: Vec<Value>,
    aliases: Vec<Value>,
    enums: Vec<Value>,
    impls: Vec<Value>,
}

impl Census {
    fn function(&mut self, sig: &syn::Signature, block: &syn::Block, line: usize) {
        let mut f = Function {
            params: BTreeMap::new(),
            local_names: BTreeSet::new(),
            bindings: Vec::new(),
            closure_params: BTreeSet::new(),
            declared: Vec::new(),
            calls: BTreeMap::new(),
            writes: Vec::new(),
            returns: Roots::new(),
        };
        let mut receiver = "none";
        for input in &sig.inputs {
            match input {
                syn::FnArg::Receiver(r) => {
                    receiver = match (&r.reference, r.mutability.is_some()) {
                        (Some(_), true) => "mut",
                        (Some(_), false) => "ref",
                        (None, _) => "value",
                    };
                    // `self: &Self` style receivers carry their type.
                    if r.colon_token.is_some() {
                        let t = r.ty.to_token_stream().to_string().replace(' ', "");
                        receiver = if t.starts_with("&mut") {
                            "mut"
                        } else if t.starts_with('&') {
                            "ref"
                        } else {
                            "value"
                        };
                    }
                }
                syn::FnArg::Typed(t) => {
                    if proof_only(&t.attrs) {
                        continue;
                    }
                    let mut names = Vec::new();
                    pattern_names(&t.pat, &mut names);
                    for n in names {
                        f.params.insert(n, t.ty.to_token_stream().to_string());
                    }
                }
            }
        }
        Collect(&mut f).visit_block(block);
        // Parameters shadowed by a local keep the local reading (conservative union below).
        let bindings = std::mem::take(&mut f.bindings);
        let mut bound = Vec::new();
        for (names, field, expr) in &bindings {
            let roots = f.roots(expr, false);
            bound.push(json!({"names":names,"field":field,"roots":roots}));
        }
        Record(&mut f).visit_block(block);
        let tail = f.tail(block, false);
        f.returns.extend(tail);
        let params: Vec<Value> = sig
            .inputs
            .iter()
            .filter_map(|i| match i {
                syn::FnArg::Typed(t) if !proof_only(&t.attrs) => {
                    let mut names = Vec::new();
                    pattern_names(&t.pat, &mut names);
                    Some(json!({"name":names.join(","),
                        "type":t.ty.to_token_stream().to_string()}))
                }
                _ => None,
            })
            .collect();
        self.rows.push(json!({"file":self.file,"context":self.context,"trait":self.trait_,
            "function":sig.ident.to_string(),"unsafe":sig.unsafety.is_some(),"line":line,
            "receiver":receiver,"params":params,
            "generics":self.generics.iter().cloned().chain(sig.generics.type_params().map(|p| p.ident.to_string())).collect::<Vec<_>>(),
            "output":match &sig.output { syn::ReturnType::Type(_, ty) => ty.to_token_stream().to_string(), syn::ReturnType::Default => String::new() },"bindings":bound,"declared":f.declared,"writes":f.writes,
            "calls":f.calls.values().collect::<Vec<_>>(),"returns":f.returns}));
    }
}

impl<'a> Visit<'a> for Census {
    fn visit_item_mod(&mut self, n: &'a syn::ItemMod) {
        if !proof_only(&n.attrs) {
            visit::visit_item_mod(self, n);
        }
    }
    fn visit_item_struct(&mut self, n: &'a syn::ItemStruct) {
        if proof_only(&n.attrs) {
            return;
        }
        let derives: Vec<String> = n
            .attrs
            .iter()
            .filter(|a| a.path().is_ident("derive"))
            .map(|a| a.meta.to_token_stream().to_string().replace(' ', ""))
            .collect();
        let fields: Vec<Value> = n
            .fields
            .iter()
            .enumerate()
            .map(|(i, f)| {
                json!({"name":f.ident.as_ref().map(ToString::to_string).unwrap_or_else(|| i.to_string()),
                "type":f.ty.to_token_stream().to_string(),
                "cfg":f.attrs.iter().filter(|a| a.path().is_ident("cfg")).map(|a| a.meta.to_token_stream().to_string()).collect::<Vec<_>>()})
            })
            .collect();
        self.structs
            .push(json!({"file":self.file,"name":n.ident.to_string(),
            "generics":n.generics.to_token_stream().to_string().replace(' ',""),
            "line":n.span().start().line,"derives":derives,"fields":fields}));
        visit::visit_item_struct(self, n);
    }
    fn visit_item_enum(&mut self, n: &'a syn::ItemEnum) {
        if !proof_only(&n.attrs) {
            self.enums
                .push(json!({"file":self.file,"name":n.ident.to_string()}));
        }
        visit::visit_item_enum(self, n);
    }
    fn visit_item_type(&mut self, n: &'a syn::ItemType) {
        if !proof_only(&n.attrs) {
            self.aliases
                .push(json!({"file":self.file,"name":n.ident.to_string(),
                "type":n.ty.to_token_stream().to_string()}));
        }
    }
    fn visit_item_impl(&mut self, n: &'a syn::ItemImpl) {
        if proof_only(&n.attrs) {
            return;
        }
        let context = n.self_ty.to_token_stream().to_string();
        let trait_ = n
            .trait_
            .as_ref()
            .map(|(_, p, _)| p.to_token_stream().to_string().replace(' ', ""))
            .unwrap_or_default();
        self.impls.push(json!({"file":self.file,"line":n.impl_token.span().start().line,
            "unsafe":n.unsafety.is_some(),"trait":trait_,"self":context.replace(' ',""),
            "generics":n.generics.params.to_token_stream().to_string().replace(' ',""),
            "where":n.generics.where_clause.as_ref().map(|w| w.to_token_stream().to_string().replace(' ',"")).unwrap_or_default()}));
        let names: Vec<String> = n
            .generics
            .type_params()
            .map(|p| p.ident.to_string())
            .collect();
        let saved = (
            std::mem::replace(&mut self.context, context),
            std::mem::replace(&mut self.trait_, trait_),
            std::mem::replace(&mut self.generics, names),
        );
        visit::visit_item_impl(self, n);
        (self.context, self.trait_, self.generics) = saved;
    }
    fn visit_impl_item_fn(&mut self, n: &'a syn::ImplItemFn) {
        if proof_only(&n.attrs) {
            return;
        }
        self.function(&n.sig, &n.block, n.sig.ident.span().start().line);
        visit::visit_impl_item_fn(self, n);
    }
    fn visit_item_fn(&mut self, n: &'a syn::ItemFn) {
        if proof_only(&n.attrs) {
            return;
        }
        let saved = (
            std::mem::take(&mut self.context),
            std::mem::take(&mut self.trait_),
            std::mem::take(&mut self.generics),
        );
        self.function(&n.sig, &n.block, n.sig.ident.span().start().line);
        visit::visit_item_fn(self, n);
        (self.context, self.trait_, self.generics) = saved;
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut census = Census {
        file: String::new(),
        context: String::new(),
        trait_: String::new(),
        generics: Vec::new(),
        rows: Vec::new(),
        structs: Vec::new(),
        aliases: Vec::new(),
        enums: Vec::new(),
        impls: Vec::new(),
    };
    for file in std::env::args().skip(1) {
        let syntax = syn::parse_file(&std::fs::read_to_string(&file)?)?;
        census.file = file;
        census.visit_file(&syntax);
    }
    println!(
        "{}",
        serde_json::to_string(&json!({"functions":census.rows,"structs":census.structs,
        "aliases":census.aliases,"enums":census.enums,"impls":census.impls}))?
    );
    Ok(())
}
