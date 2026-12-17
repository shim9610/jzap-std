"""Check the source side of the modular numeric/guard certificate.

This is a fail-closed projection checker, not a Rust interpreter. Arithmetic,
loop and credit facts come from the solver-checked projections; this checker
closes their constructor/write/call coverage and validates the actual published
expressions. Ownership, typed-layout and unsafe-caller contracts are explicit
boundaries checked by Rust, the existing memory suites and their controls.
"""
import json,re,subprocess,tempfile
from pathlib import Path
from scanner_tools import scanner
from fresh_allocation import SITES as FRESH_SITES

ROOT=Path(__file__).resolve().parents[1]


def compact(s):return re.sub(r'\s+','',s)
def canonical(s):return re.sub(r',(?=\))','',compact(s))


def parsed_operations(rows,out):
    """The syn-parsed calls, methods and macros of each site, in input order."""
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='operations-',dir=out) as tmp:
        path=Path(tmp)/'input.json';path.write_text(json.dumps(rows))
        parsed=json.loads(subprocess.check_output([str(ROOT/'target/panic-inventory/debug/unsafe_operations'),str(path)],text=True))
    key=lambda r:(r['file'],r['line'],r['column'],r['end_line'],r['end_column'],r['kind'])
    assert list(map(key,parsed))==list(map(key,rows)),'operation scanner changed the site order'
    # Issue #16 unit 2: a ghost token constructor may appear in an unsafe block
    # only as a #[cfg(verus_keep_ghost)] call argument (erased from every product
    # build), e.g. the ghost arguments of storage::deallocate. Every textual
    # occurrence in the site must carry that attribute; it is then not an
    # operation of the product build and is removed here for every consumer.
    ghost='vstd::prelude::Tracked::assume_new'
    cfg_only=('#[cfg(verus_keep_ghost)]&mut'+ghost+'()','#[cfg(verus_keep_ghost)]'+ghost+'()')
    for row,site in zip(rows,parsed):
        ops=site.get('operations',[])
        if any(op['operation']==ghost for op in ops):
            text=compact(row.get('expression',''))
            attributed=text.count(cfg_only[0])+text.count(cfg_only[1])
            assert text.count(ghost)==attributed and attributed==sum(op['operation']==ghost for op in ops), \
                ('ghost constructor in an unsafe block outside a cfg(verus_keep_ghost) argument',row.get('file'),row.get('function'))
            site['operations']=[op for op in ops if op['operation']!=ghost]
    return parsed


def audit_operations(rows,out):
    """An unsupported unsafe call must fail even without a new unsafe block."""
    parsed=parsed_operations(rows,out)
    calls=set();methods=set();macros=set()
    for site in parsed:
        for op in site.get('operations',[]):
            {'call':calls,'method':methods,'macro':macros}[op['kind']].add(op['operation'])
    allowed_calls={
        'Ok','Some','Err','core::ptr::copy','core::ptr::copy_nonoverlapping','core::ptr::read','core::ptr::drop_in_place','core::ptr::slice_from_raw_parts_mut',
        'core::slice::from_raw_parts','core::slice::from_raw_parts_mut','NonNull::new_unchecked','NonNull::slice_from_raw_parts','NonNull::dangling',
        'core::ptr::NonNull::new_unchecked','core::ptr::NonNull::slice_from_raw_parts',
        'InitSlot::new','crate::init::InitSlot::new','crate::init::InitSlot::from_raw',
        'storage::reallocate','storage::deallocate','alloc::alloc::alloc','alloc::alloc::alloc_zeroed','alloc::alloc::dealloc','alloc::alloc::realloc',
        'Self::from_raw_parts','Self::from_raw','Self::from_bytes_unchecked','Self::from_utf8_unchecked',
        'Box::from_raw_parts','Box::into_std','Vec::from_raw_parts','Self::into_raw','deallocate','crate::boxed::Box::from_raw_parts',
        'alloc::boxed::Box::from_raw','alloc::boxed::Box::into_raw','alloc::vec::Vec::from_raw_parts',
        'alloc::string::String::from_utf8_unchecked','OsString::from_encoded_bytes_unchecked',
        'Pin::new_unchecked','Pin::into_inner_unchecked','crate::boxed::Pinned::into_inner_unchecked',
        'Layout::from_size_align_unchecked','mem::align_of','crate::capacity::Capacity::from_validated_raw','core::mem::MaybeUninit::new',
        'crate::error::InitError::Storage','crate::arithmetic::bounded::wrapping_sub',
        'crate::init::prefix::initialize','prefix::initialize','initialize_one','write_next','crate::init::collection::fill',
        'grow_for_push',
    }
    allowed_methods={'as_ptr','as_mut_ptr','as_ref','as_mut','cast','add','read','write','drop_in_place','get_unchecked','get_unchecked_mut',
        'get','len','front','read','written','remaining','unvisited_len','is_aligned','mark_initialized','disarm_field','into_bytes','into_std_vec',
        'as_slice','as_str','budget','layout','size','assume_init'}
    assert calls<=allowed_calls,('unbound unsafe operation',sorted(calls-allowed_calls))
    assert methods<=allowed_methods,('unbound unsafe operation',sorted(methods-allowed_methods))
    assert macros<={'core::ptr::addr_of_mut'},('unbound unsafe operation',sorted(macros-{'core::ptr::addr_of_mut'}))
    return dict(calls=sorted(calls),methods=sorted(methods),macros=sorted(macros),sites=sum('operations' in s for s in parsed))


# Each row describes publications proved by the named model, not a list of
# hashes/symbols to excuse. Different publications require different contracts.
WRITES={
 ('src/init/collection.rs','drop'):('kani:local_cursor_publication_preserves_every_word',['*self.output=*self.current']),
 # Owner decision 8ade2a6 (scripts/slot_owners.py): the Prefix and InitSlot owner rows.
 ('src/init/prefix.rs','initialize'):('prefix_owner',['prefix.state=Checked::new(0)']),
 ('src/init/driver.rs','run'):('admitted_cursor',['*state=Checked::new(wrapping_add(index,1))']),
 ('src/boxed/buffer.rs','reserve'):('buffer_reserve',['self.ptr=ptr.cast()','self.cap=Checked::new(proposed)','self.layout=layout']),
 ('src/boxed/buffer.rs','finish'):('buffer_finish',['self.ptr=ptr.cast()','self.layout=layout']),
 ('src/boxed/buffer.rs','push'):('buffer_push',['self.len=Checked::new(needed)']),
 ('src/boxed/buffer.rs','append'):('buffer_append',['self.len=Checked::new(needed)']),
 ('src/boxed/text.rs','try_next'):('utf8_byte_cursor',['self.len=character.encode_utf8(&mutself.bytes).len()','self.position=0','self.position=wrapping_add(self.position,1)']),
 ('src/compaction.rs','keep_next'):('c_keep_next',['self.read=next_read','self.write=next_write']),
 ('src/compaction.rs','remove_next'):('c_remove_next',['self.read=next']),
 ('src/compaction.rs','keep_live'):('c_keep_live',['self.read=next_read','self.write=next_write']),
 ('src/compaction.rs','remove_live'):('c_remove_live',['self.read=next']),
 ('src/compaction.rs','stop'):('e_stop',['self.end=self.read']),
 ('src/compaction.rs','keep_next','Extraction'):('e_keep_next',['self.read=Checked::new(wrapping_add(self.read.get(),1))']),
 ('src/compaction.rs','remove_next','Extraction'):('e_remove_next',['self.read=Checked::new(wrapping_add(read,1))','self.deleted=Checked::new(wrapping_add(self.deleted.get(),1))']),
 ('src/init.rs','try_init_array'):('init_slot_owner',['self.initialized=true']),
 ('src/span.rs','clear'):('kani:both_transitions_preserve_order_and_exact_length',['self.front=self.back']),
 ('src/span.rs','next'):('kani:both_transitions_preserve_order_and_exact_length',['self.front=next']),
 ('src/span.rs','next_back'):('kani:both_transitions_preserve_order_and_exact_length',['self.back=next']),
 ('src/vec.rs','resize_storage'):('resized_owner',['self.ptr=ptr.cast()','self.cap=capacity']),
 ('src/vec.rs','try_push'):('push_growth_caller',['self.ptr=ptr','self.cap=cap']),
 ('src/vec.rs','grow_for_push'):('push_growth_caller',['*ptr=new.cast()','*cap=capacity']),
 ('src/vec.rs','try_insert'):('insertion_before_moves',['self.len=Checked::new(needed)']),
 ('src/vec.rs','pop'):('shortened_owner',['self.len=next']),
 ('src/vec.rs','remove'):('removal_before_moves',['self.len=next']),
 ('src/vec.rs','swap_remove'):('swap_remove_before_moves',['self.len=next']),
 ('src/vec.rs','truncate'):('shortened_owner',['self.len=next']),
 ('src/vec.rs','try_extend_copy'):('owner_bulk_commit',['self.len=Checked::new(needed)']),
 ('src/vec.rs','try_extend_cloned'):('owner_bulk_commit',['self.len=Checked::new(needed)']),
 ('src/vec.rs','try_append'):('append_owner',['self.len=Checked::new(needed)','other.len=Checked::new(0)']),
 ('src/vec.rs','try_split_off'):('split_owner',['tail.len=Checked::new(len)','self.len=Checked::new(at)']),
 ('src/vec.rs','try_resize_with_init'):('initialized_operation',['guard.owner.len=next']),
 ('src/vec.rs','try_clone'):('empty_owner',['copy.len=Checked::new(0)']),
 ('src/vec/convenience.rs','push_within_capacity'):('kani:within_capacity_push_preserves_every_numeric_owner',['self.len=next']),
 ('src/vec/convenience.rs','try_set_len'):('checked_owner_length',['self.len=Checked::new(new_len)']),
 ('src/vec/convenience.rs','try_extend_from_within'):('clone_within_owner',['guard.owner.len=next']),
 ('src/vec/convenience.rs','try_extend_copy_from_within'):('internal_copy_before_append',['self.len=Checked::new(needed)']),
 ('src/vec/convenience.rs','try_resize_owned'):('owned_resize_in_owner',['guard.owner.len=next','guard.owner.len=next']),
 ('src/vec/convenience.rs','try_into_array'):('owner_to_array',['self.len=Checked::new(0)']),
 ('src/vec/convenience.rs','try_from_array_in'):('array_import',['result.len=Checked::new(N)']),
 ('src/vec/convenience.rs','try_write_vectored'):('vectored_owner',['total=(total+Checked::new(part.len())).map_err(|_|Error::Capacity)?','destination=unsafe{destination.add(part.len())}','self.len=Checked::new(needed)']),
 ('src/vec/edit.rs','try_retain_mut'):('retained_in_owner',['g.owner.len=Checked::new(g.state.written())']),
 ('src/vec/edit.rs','try_dedup_by'):('dedup_in_owner',['g.owner.len=Checked::new(g.state.written())']),
 ('src/vec/edit.rs','try_drain'):('drain_constructor',['self.len=Checked::new(start)']),
 ('src/vec/edit.rs','try_extract_if'):('e_try_range',['self.len=Checked::new(0)']),
 ('src/vec/edit.rs','restore_tail'):('hole_restore',['self.owner.len=Checked::new(crate::arithmetic::bounded::wrapping_add(self.owner.len.get(),self.tail_len,))','self.tail_len=0']),
 ('src/vec/edit.rs','move_tail'):('hole_move',['self.drain.tail_start=next_tail.get()']),
 ('src/vec/edit.rs','try_finish'):('splice_operation',['self.drain.owner.len=next']),
 ('src/vec/edit.rs','stage_push'):('kani:staging_push_preserves_every_admitted_word_owner',['extra.len=next']),
 ('src/vec/staging_driver.rs','run'):('staged_collection_loop',['len=new_len','cap=new_cap','pending=value']),
 ('src/vec/edit.rs','stage_excess'):('stage_operation',['self.drain.tail_start=next_tail.get()','self.drain.owner.len=next_len','extra.len=Checked::new(0)']),
 ('src/vec/ownership.rs','into_iter'):('owned_iterator_constructor',['self.len=Checked::new(0)']),
}


# `Vec::try_reuse_larger_buffer`, compared whole (comments removed).
EXCHANGE=('ifself.len()>=other.len()||self.max_len()!=other.max_len()||!self.policy.budget().is_metered()'
    '||!self.policy.budget().same_domain(other.policy.budget()){returnOk(false);}'
    'letneeded=required_len(self.len(),other.len(),self.max_len())?;'
    'ifother.capacity()<needed{ifself.capacity()>=needed{returnOk(false);}other.try_reserve_exact(self.len())?;}'
    'mem::swap(&mutself.ptr,&mutother.ptr);mem::swap(&mutself.len,&mutother.len);mem::swap(&mutself.cap,&mutother.cap);Ok(true)')
# The storage words of the tracked owners (`Vec`, `Buffer`). A mutable borrow
# of one of them publishes like an assignment, so it is bound like one.
OWNER_WORDS=('ptr','len','cap','limit','layout')
# The contract that states the premise of each lend, and the borrowed places in
# source order. `init::collection::fill` publishes the lent length through
# `Commit::drop`; `Vec::try_reuse_larger_buffer` exchanges the words of two owners.
LENDS={
 ('src/boxed/buffer.rs','collect'):('buffer_span',['&mutself.len']),
 ('src/boxed/buffer.rs','collect_rest'):('buffer_span',['&mutself.len']),
 ('src/vec/edit.rs','fill'):('splice_fill_loop',['&mutself.drain.owner.len']),
 ('src/vec/edit.rs','stage_batch'):('splice_fill_loop',['&mutextra.len']),
 ('src/vec.rs','try_reuse_larger_buffer'):('exchanged_owners',['&mutself.ptr','&mutother.ptr','&mutself.len','&mutother.len','&mutself.cap','&mutother.cap']),
}


# The closure harnesses that make a lend themselves (issue #16, unit 1 step 9).
# A harness cannot enter `collect` or `collect_rest` at the lend, so it repeats
# the product statement on a `closure_owner`. Each pair is (product text,
# harness text), compacted and without comments; each occurs exactly once in
# its function, in this order. The statement that holds the lend is the
# product statement with `owner.` for `self.`; the other pairs pin the producer
# of the end argument.
LEND_HARNESSES={
 ('src/boxed/buffer.rs','collect'):dict(product='fn collect<',proof='src/boxed/buffer_proofs.rs',
   harness='boxed::buffer::proofs::closure_collect_lend_preserves_the_invariant_for_every_unit_owner_and_open_source',
   statements=[('letreserved_end=self.reserve(lower,lower)','letOk(reserved_end)=owner.reserve(lower,lower)else{'),
               ('crate::init::collection::fill(self.ptr,&mutself.len,reserved_end,&mutiter)',
                'crate::init::collection::fill(owner.ptr,&mutowner.len,reserved_end,&mutiter)')]),
 ('src/boxed/buffer.rs','collect_rest'):dict(product='fn collect_rest<',proof='src/boxed/buffer_proofs.rs',
   harness='boxed::buffer::proofs::closure_collect_rest_lend_preserves_the_invariant_for_every_unit_owner_and_open_source',
   statements=[('crate::init::collection::fill(self.ptr,&mutself.len,self.cap.get(),&mutiter)',
                'crate::init::collection::fill(owner.ptr,&mutowner.len,owner.cap.get(),&mutiter)')]),
}


def lend_harness_texts(root):
    """Check LEND_HARNESSES against the product and proof source; return the rows."""
    from verify_edit_loops import block
    root=Path(root);checked=[]
    def body(text,marker):return compact(re.sub(r'//[^\n]*','',block(text,marker)))
    def ordered(text,parts,where):
        position=0
        for part in parts:
            assert text.count(part)==1,('lend statement must occur exactly once',where,part)
            assert text.index(part)>=position,('lend statements out of order',where,part)
            position=text.index(part)
    for (file,function),row in LEND_HARNESSES.items():
        contract,lends=LENDS[(file,function)]
        product=body((root/file).read_text(),row['product'])
        harness=body((root/row['proof']).read_text(),'fn '+row['harness'].rsplit('::',1)[1]+'(')
        ordered(product,[p for p,_ in row['statements']],(file,function))
        ordered(harness,[h for _,h in row['statements']],row['harness'])
        holding=[(p,h) for p,h in row['statements'] if any(lend in p for lend in lends)]
        assert len(holding)==1,('one pinned statement holds the lend',file,function)
        p,h=holding[0]
        assert h==p.replace('self.','owner.'),('the harness lend differs from the product lend',file,function)
        assert all(lend in p and lend.replace('self.','owner.') in h for lend in lends),(file,function)
        checked.append(dict(file=file,function=function,contract=contract,harness=row['harness'],statements=row['statements']))
    return checked


def area(row):
    """The binding domain of one row; `foundation` is the domain of this file."""
    from verify_string import is_string
    from shared_bindings import separate
    from btree_bindings import is_btree
    from bplus_bindings import is_bplus
    from hash_map_bindings import is_hash_map
    from verify_hash_set import is_hash_set
    from verify_binary_heap import is_binary_heap
    from verify_deque import is_deque
    from verify_scratch_slice import is_scratch_slice
    file=row['file']
    for name,member in (('string',is_string),('btree',is_btree),('bplus',is_bplus),('hash-map',is_hash_map),
                        ('hash-set',is_hash_set),('binary-heap',is_binary_heap),('deque',is_deque),('scratch-slice',is_scratch_slice)):
        if member(file):return name
    return 'shared' if separate(row) else 'foundation'


def lend_bindings(rows,proof):
    """Bind every mutable borrow and pattern binding of an owner word.

    `rows` is the whole inventory, before any area is filtered out: an owner
    word borrowed in a file of another area fails here instead of being
    dropped by that area's filter. Borrows of other fields are counted per
    area and returned; they are recorded by the scanner and bound nowhere.
    """
    seen={};bindings=[];other={}
    for row in rows:
        if row['kind'] not in ('field_borrow','field_pattern'):continue
        detail=row['detail'];members=detail.get('members',[detail['member']])
        if not set(members)&set(OWNER_WORDS):
            other[area(row)]=other.get(area(row),0)+1
            continue
        assert row['kind']=='field_borrow',('unbound owner-word pattern binding',row)
        assert area(row)=='foundation',('owner-word borrow in a separately bound area',row)
        key=(row['file'],row['function']);assert key in LENDS,('unbound owner-word borrow',row)
        contract,expected=LENDS[key];position=seen.get(key,0)
        assert position<len(expected) and compact(row['expression'])==expected[position],('unbound owner-word borrow',row,expected)
        seen[key]=position+1
        bindings.append(dict(site=row,contract=proof(contract),role='state-lend'))
    for key,(_,expected) in LENDS.items():assert seen.get(key)==len(expected),('missing expected owner-word borrow',key)
    return bindings,dict(sorted(other.items()))


def compaction_leaves(root, unsafe_rows, state_rows):
    """Read-only correspondence checks; no proof program is generated here."""
    from verify_edit_loops import block
    source=(Path(root)/'src/vec/edit.rs').read_text()
    transfer=canonical("""unsafe { if retain {
        core::ptr::copy_nonoverlapping(pointer.as_ptr().add(read),pointer.as_ptr().add(write),1);
    } else {core::ptr::drop_in_place(pointer.as_ptr().add(read));}}""")
    # Dedup uses the unpaired sweep: its loop then matches std's block layout.
    for name,paired,dedup in [('try_retain_mut','false',False),('try_dedup_by','false',True)]:
        body=canonical(block(source,'pub fn '+name+'<'))
        assert body.count('super::compaction_driver::run::<'+paired+',E,_,_>(&mutg.state,original,')==1, ('compaction driver routing',name)
        assert body.count('letpointer=g.owner.ptr;')==1, ('compaction allocation identity',name)
        actual=[canonical(row['expression']) for row in unsafe_rows
                if row['file']=='src/vec/edit.rs' and row['function']==name and row['kind']=='unsafe_block']
        expected=[canonical('unsafe {&mut*pointer.as_ptr().add(read)}')]
        if dedup:
            expected.append(canonical('unsafe {&mut*pointer.as_ptr().add(previous)}'))
            assert 'letprevious=crate::arithmetic::bounded::wrapping_sub(write,1);' in body
            assert '.map(|duplicate|!duplicate)' in body
        else:
            assert 'keep(unsafe{&mut*pointer.as_ptr().add(read)})' in body, ('compaction predicate routing',name)
        assert actual==expected+[transfer], ('compaction physical leaf routing',name,actual)
        # The thin unsafe adapter must contain only the reviewed initializers,
        # exact leaves, driver invocation and length publication. This rejects
        # index shadowing or extra owner mutations without projecting a body.
        bodies=[r for r in state_rows if r['file']=='src/vec/edit.rs' and r['function']==name and r['kind']=='body']
        assert len(bodies)==1, ('compaction adapter body',name)
        normalize=lambda value:re.sub(r',(?=[)}])','',canonical(value))
        scan='|read,_write|{keep(unsafe{&mut*pointer.as_ptr().add(read)})}'
        if dedup:
            scan='|read,write|{let previous=crate::arithmetic::bounded::wrapping_sub(write,1);same(unsafe{&mut*pointer.as_ptr().add(read)},unsafe{&mut*pointer.as_ptr().add(previous)}).map(|duplicate|!duplicate)}'
        action='|read,write,retain|{'+transfer+'}'
        shape=['let original=self.len.get();']
        if dedup:shape+=['if original<2{return Ok(());}']
        constructor='first_kept' if dedup else 'full'
        shape+=['let mut g=Compact{owner:self,state:Compaction::'+constructor+'(original)};',
                'let pointer=g.owner.ptr;',
                'super::compaction_driver::run::<'+paired+',E,_,_>(&mut g.state,original,'+scan+','+action+')?;',
                'g.owner.len=Checked::new(g.state.written());','mem::forget(g);','Ok(())']
        assert list(map(normalize,bodies[0]['detail']['statements']))==list(map(normalize,shape)), ('compaction adapter statements',name)
    extraction=source[source.index('for ExtractIf'):]
    adapter=canonical(block(extraction,'fn next('))
    assert adapter.count('super::compaction_driver::extract_next::<E,_,_>')==1, 'extraction driver routing'
    actual=[canonical(row['expression']) for row in unsafe_rows
            if row['file']=='src/vec/edit.rs' and row['function']=='next' and row['context'].startswith('ExtractIf') and row['kind']=='unsafe_block']
    transfer='unsafe {core::ptr::copy_nonoverlapping(pointer.as_ptr().add(read),pointer.as_ptr().add(write),1);}'
    expected=['unsafe {&mut *pointer.as_ptr().add(read)}',transfer,'unsafe {core::ptr::read(pointer.as_ptr().add(read))}']
    assert actual==list(map(canonical,expected)), ('extraction physical leaf routing',actual)
    bodies=[r for r in state_rows if r['file']=='src/vec/edit.rs' and r['function']=='next' and r['context'].startswith('ExtractIf') and r['kind']=='body']
    shape=['let pointer=self.owner.ptr;','let filter=&mut self.filter;',
           'let result=super::compaction_driver::extract_next::<E,_,_>(&mut self.state,|read|{filter(unsafe{&mut *pointer.as_ptr().add(read)})},|read,write|{'+transfer+'});',
           'match result {Ok(Some(read))=>Some(Ok(unsafe{core::ptr::read(pointer.as_ptr().add(read))})),Ok(None)=>None,Err(error)=>self.fail(error)}']
    assert len(bodies)==1 and list(map(normalize,bodies[0]['detail']['statements']))==list(map(normalize,shape)), 'extraction adapter statements'
    assert canonical(block(source[source.index('impl<T, F, P: AllocationPolicy, L: LengthPolicy> ExtractIf'):],'fn fail<'))=='self.state.stop();Some(Err(error))', 'extraction cold error routing'
    stage_bodies=[r for r in state_rows if r['file']=='src/vec/edit.rs' and r['function']=='stage_excess' and r['kind']=='body']
    assert len(stage_bodies)==1, 'staging controller AST body'
    stage=canonical(stage_bodies[0]['expression'])[1:-1].split('lettotal',1)[0]
    prefix='let available = ((Checked::new(self.drain.owner.max_len()) - self.drain.owner.len).map_err(|_| Error::Capacity)? - Checked::new(self.drain.tail_len)).map_err(|_| Error::Capacity)?.get();\nlet mut extra = Vec::<T, P>::with_limit_in(available, self.drain.owner.policy.try_clone()?);\nlet (staged, _, _) = super::staging_driver::run(first, available, mem::size_of::<T>(), extra.capacity(), |_index, _cap, value| { let reply = stage_batch(&mut extra, &mut self.replacement, value); (reply, extra.len.get(), extra.capacity()) },);\nif !staged? { return Err(InitError::Storage(Error::Capacity)); }'
    assert stage==canonical(prefix), 'staging controller arguments and error routing'
    leaf_bodies=[r for r in state_rows if r['file']=='src/vec/edit.rs' and r['function']=='stage_push' and r['kind']=='body']
    assert len(leaf_bodies)==1, 'owning staging leaf AST body'
    leaf=canonical(leaf_bodies[0]['expression'])[1:-1]
    expected='let next = (extra.len + Checked::new(1)).map_err(|_| Error::Capacity)?;\nextra.try_reserve(1)?;\nunsafe { extra.ptr.as_ptr().add(extra.len.get()).write(value) };\nextra.len = next;\nOk(extra.capacity())'
    assert leaf==canonical(expected), 'owning staging leaf and publication'
    guard=canonical(block(source[source.index('Drop for Compact'):],'fn drop('))
    assert guard.startswith('ifself.state.read()==self.state.written(){return;}')


def check(root,generated,rows,unsafe_rows,kani_harnesses):
    from verify_string import is_string
    from shared_bindings import separate, check as check_shared
    from btree_bindings import is_btree
    from bplus_bindings import check as check_bplus, is_bplus
    from hash_map_bindings import is_hash_map,is_copy_capability_site
    from verify_hash_set import is_hash_set,bindings as check_hash_set
    from verify_binary_heap import is_binary_heap,bindings as check_binary_heap
    from verify_deque import is_deque,bindings as check_deque
    from verify_scratch_slice import is_scratch_slice,bindings as scratch_bindings
    from init_bindings import check as check_init
    check_init(root)
    check_binary_heap(root)
    check_deque(root)
    scratch_bindings(root)
    check_shared(root, rows)
    # Set fields own an already-validated map, not independent raw metadata.
    # Require its exact reviewed safe delegation and empty unsafe inventory
    # before handing that domain to the separate actual-Rust set checks.
    check_hash_set(root)
    # The B+ audit verifies the source-bound initialized prefix and snapshot separately.
    check_bplus(root)
    inventory_rows=rows
    rows=[r for r in rows if not is_string(r['file']) and not separate(r) and not is_btree(r['file']) and not is_bplus(r['file']) and not is_hash_map(r['file']) and not is_hash_set(r['file']) and not is_copy_capability_site(r) and not is_binary_heap(r['file']) and not is_deque(r['file']) and not is_scratch_slice(r['file'])]
    unsafe_rows=[r for r in unsafe_rows if not is_string(r['file']) and not separate(r) and not is_btree(r['file']) and not is_bplus(r['file']) and not is_hash_map(r['file']) and not is_hash_set(r['file']) and not is_copy_capability_site(r) and not is_binary_heap(r['file']) and not is_deque(r['file']) and not is_scratch_slice(r['file'])]
    compaction_leaves(root,unsafe_rows,rows)
    from premise_status import verified_function_names
    # Exec and proof functions only: a spec fn name is not a verified contract.
    root=Path(root);theorems=verified_function_names(generated)
    for filename in ('state-adapters.rs','budget-adapters.rs','budget-ledger.rs','vec-adapters.rs','layout-adapters.rs','init-adapters.rs'):
        adapter=ROOT/'tools/direct-verus'/filename
        if 'include!('+json.dumps(str(adapter),ensure_ascii=False)+')' in generated:
            # Namespace routing only. Verus checks the maintained include in the
            # actual product crate; no declaration name is accepted as a proof.
            theorems |= verified_function_names(adapter.read_text())
    assert not [r for r in rows if r['kind']=='explicit_exit'],('explicit product exit', [r for r in rows if r['kind']=='explicit_exit'])
    seen={};bindings=[]
    def proof(name):
        if name.startswith('kani:'):assert name[5:] in kani_harnesses,name
        else:assert name in theorems,('missing verified contract',name)
        return name
    for row in rows:
        if row['kind']!='write':continue
        f,fn,ctx=row['file'],row['function'],row['context'];e=compact(row['expression'])
        key=(f,fn,ctx.split('<')[0].strip())
        if key not in WRITES:key=(f,fn)
        if key in WRITES:
            contract,expected=WRITES[key];position=seen.get(key,0)
            assert position<len(expected) and e==expected[position],('unbound publication',row,expected)
            seen[key]=position+1
        elif f=='src/vec/edit.rs' and fn=='drop':
            assert ctx.startswith(('ExtractIf','Compact')), ('unbound edit guard publication',row)
            contract='kani:extraction_drop_restores_every_numeric_cursor_exactly' if ctx.startswith('ExtractIf') else 'c_restored_len'
            expected='self.owner.len=Checked::new(self.state.restored_len())'
            assert e==expected,('unbound guard publication',row)
        elif f=='src/init.rs' and fn in ('write','finish','mark_initialized','disarm_field'):
            expected='self.initialized='+('true' if fn in ('write','mark_initialized') else 'false')
            assert e==expected,('unbound initialization state',row)
            # Issue #16, group A (applied by precedent on 2026-12-10): the two stores of the public
            # unsafe fns are bound to their documented contracts (trust-boundary, public-unsafe-caller).
            contract={'mark_initialized':'init_mark_initialized_caller','disarm_field':'init_disarm_field_caller'}.get(fn,'init_slot_owner')
        elif e=='*self=replacement':
            # A complete Rust owner/value is moved, not a raw numeric state.
            # New owners are covered by the constructor/transition closure.
            contract='replaced_owner'
        elif f=='src/iter.rs':
            # No unsafe code and no storage state: the defaults and Take count
            # down a checked counter and move values. No caller premise exists.
            assert e in ('remaining=next','self.remaining=next','value=f(value,item).map_err(TryFoldError::Operation)?'),row
            assert 'unsafe' not in (Path(root)/f).read_text(),'unsafe code in src/iter.rs'
            contract='safe_iterator_state'
        elif ctx.startswith('Writer'):
            assert e=='self.error=Some(e)',row
            contract='extend_operation'
        else:raise AssertionError(('unbound state write',row))
        bindings.append(dict(site=row,contract=proof(contract),role='state-publication'))
    for key,(contract,expected) in WRITES.items():assert seen.get(key)==len(expected),('missing expected publication',key)
    lends,other_borrows=lend_bindings(inventory_rows,proof)
    bindings+=lends
    lend_harness_texts(root)
    assert not [r for r in rows if r['kind']=='compaction_driver_import'], 'unbound compaction driver import'
    entries=[r for r in rows if r['kind']=='compaction_driver_reference']
    expected_entries={
        ('try_retain_mut','super::compaction_driver::run::<false,E,_,_>'):'retained_in_owner',
        ('try_dedup_by','super::compaction_driver::run::<false,E,_,_>'):'dedup_in_owner',
        ('next','super::compaction_driver::extract_next::<E,_,_>'):'extract_next_loop',
        ('stage_excess','super::staging_driver::run'):'staged_collection_loop',
    }
    found_entries=[]
    for row in entries:
        key=(row['function'],canonical(row['expression']))
        assert row['file']=='src/vec/edit.rs' and key in expected_entries, ('unbound compaction driver entry',row)
        if row['function']=='next':assert row['context'].startswith('ExtractIf'), 'unbound extraction driver context'
        found_entries.append(key)
        bindings.append(dict(site=row,contract=proof(expected_entries[key]),role='direct-compaction-entry'))
    assert len(found_entries)==len(expected_entries) and set(found_entries)==set(expected_entries), 'compaction driver entry set changed'

    # Only the directly verified control driver may call pre-admitted steps.
    # Reject references/escapes and route each actual call to the direct adapter.
    admitted={'keep_live':1,'remove_live':1}
    admitted_seen={name:0 for name in admitted}
    assert not [r for r in rows if r['kind']=='admitted_reference'], 'unbound admitted-step reference'
    for row in rows:
        if row['kind']!='admitted_step':continue
        expression=canonical(row['expression']);name=row['detail']['method']
        assert row['file']=='src/vec/compaction_driver.rs' and row['function']=='compact_one' and expression=='state.'+name+'()', 'unbound admitted cursor step'
        assert name in admitted, 'unbound admitted cursor method'
        admitted_seen[name]+=1
        bindings.append(dict(site=row,contract=proof('dedup_loop'),role='direct-admitted-cursor-step'))
    assert admitted_seen==admitted,('admitted step set changed',admitted_seen)

    # Accounting calls must use the source owner's policy and exact old/new
    # layout sizes. Extra debits, reservation swaps and duplicate releases are
    # rejected, even if the enclosing function already has another binding.
    protocol={
      ('src/boxed/buffer.rs','push'):('buffer_push',['self.reserve(1,hint)']),
      ('src/boxed/buffer.rs','append'):('buffer_reserve',['self.reserve(values.len(),values.len())']),
      ('src/boxed/buffer.rs','collect'):('buffer_collect',['self.reserve(lower,lower)']),
      ('src/boxed/call.rs','drop'):('released_credit',['self.policy.budget().release(self.bytes,#[cfg(verus_keep_ghost)]&mutvstd::prelude::Tracked::assume_new(),#[cfg(verus_keep_ghost)]vstd::prelude::Tracked::assume_new())']),
      ('src/boxed/owned.rs','try_from_std_in'):('allocation_credit',['policy.budget().reserve(layout.size())','r.commit().retain()','r.commit()']),
      ('src/boxed/slice.rs','try_from_std_vec_in'):('allocation_credit',['policy.budget().reserve(new.size())','r.commit().retain()','r.commit()']),
      # The `#[cfg(verus_keep_ghost)]` arguments exist only in the Verus build
      # (rule F) and are pinned here verbatim: the ledger methods take the
      # ghost ledger and tokens there; the unverified Drop bodies pass
      # `Tracked::assume_new()` (docs/premise-proofs.md, unit 2).
      ('src/budget.rs','reserve'):('ledger_reserve',['self.available.set(available,#[cfg(verus_keep_ghost)]g)']),
      ('src/budget.rs','release'):('ledger_release',['self.occupied.set(budget_numeric::retire(self.occupied.get(#[cfg(verus_keep_ghost)]g),bytes),#[cfg(verus_keep_ghost)]g)','self.available.set(budget_numeric::credit(self.available.get(#[cfg(verus_keep_ghost)]g),bytes),#[cfg(verus_keep_ghost)]g)']),
      ('src/budget.rs','commit'):('ledger_commit',['self.budget.occupied.set(budget_numeric::credit(self.budget.occupied.get(#[cfg(verus_keep_ghost)]g),bytes),#[cfg(verus_keep_ghost)]g)']),
      ('src/budget.rs','drop'):('ledger_cancel',['self.budget.available.set(budget_numeric::credit(self.budget.available.get(#[cfg(verus_keep_ghost)]&Tracked::assume_new()),self.bytes),#[cfg(verus_keep_ghost)]&mutTracked::assume_new())','self.budget.release(self.bytes,#[cfg(verus_keep_ghost)]&mutTracked::assume_new(),#[cfg(verus_keep_ghost)]Tracked::assume_new())']),
      # The verification-only models of the two Drop bodies (pinned to them by
      # scripts/pinned_drop.py) carry the same two calls with ghost arguments.
      ('src/budget.rs','drop_model'):('ledger_cancel',['self.budget.available.set(budget_numeric::credit(self.budget.available.get(#[cfg(verus_keep_ghost)]g),self.bytes),#[cfg(verus_keep_ghost)]g)','self.budget.release(self.bytes,#[cfg(verus_keep_ghost)]g,#[cfg(verus_keep_ghost)]token)']),
      ('src/storage.rs','allocate_impl'):('allocation_credit',['budget.reserve(layout.size())','r.commit().retain()','r.commit()']),
      ('src/storage.rs','deallocate'):('released_credit',['budget.release(layout.size(),#[cfg(verus_keep_ghost)]g,#[cfg(verus_keep_ghost)]token)']),
      ('src/storage.rs','reallocate'):('reallocation_credit',['budget.reserve(new.size())','reservation.commit().retain()','reservation.commit()','budget.release(old.size(),#[cfg(verus_keep_ghost)]&mutvstd::prelude::Tracked::assume_new(),#[cfg(verus_keep_ghost)]vstd::prelude::Tracked::assume_new())']),
      ('src/vec/ownership.rs','try_from_std_in'):('allocation_credit',['policy.budget().reserve(layout.size())','r.commit().retain()','r.commit()']),
      ('src/vec/ownership.rs','into_std'):('released_credit',['policy.budget().release(bytes,#[cfg(verus_keep_ghost)]&mutvstd::prelude::Tracked::assume_new(),#[cfg(verus_keep_ghost)]vstd::prelude::Tracked::assume_new())']),
    }
    protocol_seen={}
    for row in rows:
        if row['kind']!='protocol_method':continue
        key=(row['file'],row['function']);assert key in protocol,('unbound accounting call',row)
        contract,expected=protocol[key];n=protocol_seen.get(key,0)
        assert n<len(expected) and canonical(row['expression'])==canonical(expected[n]),('accounting argument/order mismatch',row,expected)
        protocol_seen[key]=n+1
        bindings.append(dict(site=row,contract=proof(contract),role='accounting-call'))
    for key,(_,expected) in protocol.items():assert protocol_seen.get(key)==len(expected),('missing accounting call',key)

    storage_calls={
      ('src/boxed.rs','try_new_in'):['storage::allocate(Layout::new::<T>(),policy.budget())'],
      ('src/boxed.rs','try_init_in'):['storage::allocate(Layout::new::<T>(),policy.budget())'],
      ('src/boxed.rs','try_clone'):['storage::allocate(Layout::new::<T>(),policy.budget())'],
      ('src/boxed.rs','drop'):['storage::deallocate(self.0,self.1,self.2,#[cfg(verus_keep_ghost)]&mutvstd::prelude::Tracked::assume_new(),#[cfg(verus_keep_ghost)]vstd::prelude::Tracked::assume_new())'],
      ('src/boxed/buffer.rs','reserve'):['storage::reallocate(self.ptr.cast(),self.layout,layout,self.policy.budget())'],
      ('src/boxed/buffer.rs','finish'):['storage::reallocate(self.ptr.cast(),self.layout,layout,self.policy.budget())'],
      ('src/boxed/owned.rs','try_new_uninit_in'):['storage::allocate(Layout::new::<T>(),policy.budget())'],
      ('src/boxed/owned.rs','try_new_zeroed_in'):['storage::allocate_zeroed(Layout::new::<T>(),policy.budget())'],
      ('src/boxed/slice.rs','try_init_slice_in'):['storage::allocate(layout,policy.budget())'],
      ('src/boxed/slice.rs','try_copy_from_slice_in'):['storage::allocate(layout,policy.budget())'],
      ('src/boxed/slice.rs','try_new_uninit_slice_in'):['storage::allocate(layout,policy.budget())'],
      ('src/boxed/slice.rs','try_new_zeroed_slice_in'):['storage::allocate_zeroed(layout,policy.budget())'],
      ('src/boxed/slice.rs','try_from_std_vec_in'):['storage::reallocate(ptr.cast(),old,new,crate::budget::Accounting::Unmetered)'],
      ('src/storage.rs','reallocate'):['allocate(new,budget)','deallocate(ptr,old,budget,#[cfg(verus_keep_ghost)]&mutvstd::prelude::Tracked::assume_new(),#[cfg(verus_keep_ghost)]vstd::prelude::Tracked::assume_new())'],
      ('src/vec.rs','resize_storage'):['storage::allocate(new_layout,self.policy.budget())','storage::reallocate(self.ptr.cast(),self.layout(),new_layout,self.policy.budget())'],
      ('src/vec.rs','grow_for_push'):['storage::allocate(new_layout,budget)','storage::reallocate(ptr.cast(),cap.layout(),new_layout,budget)'],
      ('src/vec.rs','drop'):['storage::deallocate(self.0,self.1,self.2,#[cfg(verus_keep_ghost)]&mutvstd::prelude::Tracked::assume_new(),#[cfg(verus_keep_ghost)]vstd::prelude::Tracked::assume_new())'],
    }
    storage_seen={}
    for row in rows:
        if row['kind']!='protocol_call':continue
        callee=compact(row['detail']['callee']);last=callee.split('::')[-1]
        if last not in ('allocate','allocate_zeroed','reallocate','deallocate'):continue
        key=(row['file'],row['function']);assert key in storage_calls,('unbound storage call',row)
        n=storage_seen.get(key,0);expected=storage_calls[key]
        assert n<len(expected) and canonical(row['expression'])==canonical(expected[n]),('storage policy/layout mismatch',row,expected)
        storage_seen[key]=n+1
        contract='reallocation_credit' if last=='reallocate' else 'released_credit' if last=='deallocate' else 'allocation_credit'
        bindings.append(dict(site=row,contract=proof(contract),role='storage-call'))
    for key,expected in storage_calls.items():assert storage_seen.get(key)==len(expected),('missing storage call',key)
    # Tuple guards retain the exact allocation/layout/policy through callbacks
    # and Drop. They are constructors too, despite having no named fields.
    guard_calls={
      ('src/boxed.rs','try_init_in'):'AllocationGuard(ptr.cast(),Layout::new::<T>(),policy.budget())',
      ('src/boxed.rs','drop'):'AllocationGuard(self.ptr.cast(),layout,self.policy.budget())',
      ('src/boxed/buffer.rs','drop'):'AllocationGuard(self.ptr.cast(),self.layout,self.policy.budget())',
      ('src/boxed/owned.rs','into_inner'):'AllocationGuard(ptr.cast(),Layout::new::<T>(),policy.budget())',
      ('src/boxed/slice.rs','try_init_slice_in'):'AllocationGuard(ptr.cast(),layout,policy.budget())',
      ('src/boxed/slice.rs','drop'):'AllocationGuard(self.ptr.cast(),self.layout,self.policy.budget())',
      ('src/vec.rs','drop'):'Allocation(self.ptr.cast(),self.layout(),self.policy.budget())',
    }
    guards_seen=set()
    for row in rows:
        if row['kind']!='protocol_call' or row['detail']['callee'] not in ('AllocationGuard','Allocation'):continue
        key=(row['file'],row['function'])
        assert key in guard_calls and key not in guards_seen and canonical(row['expression'])==guard_calls[key],('allocation guard identity/layout mismatch',row)
        guards_seen.add(key);bindings.append(dict(site=row,contract=proof('transferred_credit'),role='allocation-guard'))
    assert guards_seen==set(guard_calls),('missing allocation guard',set(guard_calls)-guards_seen)

    # Constructor field expressions are checked separately from writes: new
    # fields and alternate factories cannot inherit an existing certificate.
    factories={
      ('Buffer','new') : ('empty_buffer',dict(ptr='NonNull::dangling()',len='Checked::new(0)',cap='Checked::new(0)',layout='Layout::new::<[T;0]>()',policy='policy')),
      ('MemoryBudget','new'):('ledger_new',dict(limit='limit',occupied='LedgerCell::new(0,#[cfg(verus_keep_ghost)]opening,)',available='LedgerCell::new(limit,#[cfg(verus_keep_ghost)]opening,)')),
      ('MemoryBudget','reserve'):('ledger_reserve',dict(budget='self',bytes='bytes')),
      ('Reservation','commit'):('ledger_commit',dict(budget='self.budget',bytes='bytes')),
      ('InitSlot','new'):('init_slot_owner',dict(ptr='ptr',initialized='false',marker='PhantomData')),
      ('Compaction','full'):('c_full',dict(read='Checked::new(0)',write='Checked::new(0)',original='Checked::new(original)')),
      ('Compaction','first_kept'):('c_first_kept',dict(read='Checked::new(first)',write='Checked::new(first)',original='Checked::new(original)')),
      ('Compaction','try_prefix'):('c_try_prefix',dict(read='Checked::new(start)',write='Checked::new(start)',original='Checked::new(original)')),
      ('Extraction','try_range'):('e_try_range',dict(read='Checked::new(start)',deleted='Checked::new(0)',end='Checked::new(end)',total='Checked::new(total)')),
      ('Span','full'):('kani:full_constructor_establishes_order',dict(front='Checked::new(0)',back='Checked::new(end)')),
      ('Span','try_new'):('kani:both_transitions_preserve_order_and_exact_length',dict(front='Checked::new(front)',back='Checked::new(back)')),
    }
    fields={}
    for row in rows:
        if row['kind']!='field':continue
        d=row['detail'];ctor=compact(d['constructor']);ctx=compact(row['context']).split('<')[0];fn=row['function']
        if ctor in ('Rejected','Error::Allocation','Error::Budget'):continue
        identity=(row['file'],row['context'],fn,ctor)
        fields.setdefault(identity,[]).append(row)
    for (f,context,fn,ctor),items in fields.items():
        ctx=compact(context).split('<')[0]
        actual={compact(x['detail']['field']):compact(x['detail']['value']) for x in items}
        assert len(actual)==len(items),('duplicate fields',items)
        if ctor in ('Self','Reservation','Charge') and (ctx,fn) in factories:
            contract,expected=factories[(ctx,fn)];assert actual==expected,(f,ctx,fn,actual,expected)
        elif ctx=='Vec' and ctor=='Self':
            if fn in ('new','empty'):contract='empty_owner'
            elif fn=='from_raw_parts':contract='raw_parts_owner'
            elif fn=='try_from_std_in':contract='adopted_owner'
            elif fn=='from_boxed_slice':contract='boxed_to_owner'
            else:raise AssertionError(('unbound Vec factory',items))
            assert set(actual)=={'ptr','len','cap','policy','limit','marker'},items
            assert actual['marker']=='PhantomData',items
            assert actual['policy']==('Unmetered' if fn=='new' else 'policy'),items
            assert actual['limit']==('Unlimited' if fn in ('new','from_boxed_slice') else 'limit'),items
            if fn in ('new','empty'):
                assert actual['ptr']=='NonNull::dangling()' and actual['len']=='Checked::new(0)',items
            else:
                assert actual['ptr']==('ptr.cast()' if fn=='from_boxed_slice' else 'ptr'),items
                assert actual['len']=='Checked::new(len)',items
                assert actual['cap']==('unsafe{crate::capacity::Capacity::from_validated_raw(capacity)}' if fn=='from_raw_parts' else 'capacity'),items
        elif ctx=='Box' and ctor=='Self':
            assert fn in ('try_new_in','try_init_in','try_clone','from_raw_parts') and actual==dict(ptr='ptr',policy='policy',marker='PhantomData'),items
            contract='allocation_credit' if fn!='from_raw_parts' else 'transferred_credit'
        elif ctx=='Capacity' and ctor=='Self':
            assert fn in ('empty','try_new','for_slice','from_validated_raw'),items
            assert set(actual)=={'count','element'} and actual['element']=='PhantomData',items
            expected='Checked::new(logical_capacity(mem::size_of::<T>(),0,limit))' if fn=='empty' else 'Checked::new(count)'
            assert actual['count']==expected,items
            # Issue #16, group A: the for_slice count is the bytes of a safe slice (core-semantics).
            contract='empty_owner' if fn=='empty' else 'slice_capacity_caller' if fn=='for_slice' else 'capacity_bytes'
        elif ctor == 'Prefix':
            assert f=='src/init/prefix.rs' and fn=='initialize', items
            assert actual==dict(ptr='ptr',state='Checked::new(0)'), items
            contract='prefix_owner'
        elif ctor == 'Commit':
            assert f=='src/init/collection.rs' and fn=='fill' and not ctx, items
            assert actual==dict(output='state',current='&mutcurrent'), items
            contract='kani:local_cursor_publication_preserves_every_word'
        elif ctor=='SuffixGuard':
            assert actual==dict(owner='self',original='original'),items
            assert fn in ('try_resize_with_init','try_extend_fallible','try_extend_from_within','try_resize_owned','try_write_fmt'),items
            # Owner decision of 2026-12-08: the harness contract is for rows in Vec<T, P, L>. The guard of
            # Vec<u8>::try_write_fmt is bound to the stated model of that function, with its Writer rows.
            contract='extend_operation' if fn=='try_write_fmt' else 'kani:suffix_guard_restores_every_admitted_original_length'
        elif ctor=='Compact':
            assert fn in ('try_retain_mut','try_dedup_by'),items
            expected='Compaction::full(original)' if fn=='try_retain_mut' else 'Compaction::first_kept(original)'
            assert actual==dict(owner='self',state=expected),('compaction initial state',items)
            contract='retained_in_owner' if fn=='try_retain_mut' else 'dedup_in_owner'
        elif ctor=='Drain':
            assert actual==dict(owner='self',span='span',tail_start='end',tail_len='tail_len') and fn=='try_drain',items
            contract='drain_constructor'
        elif ctor=='ExtractIf':
            assert actual==dict(owner='self',filter='filter',state='state') and fn=='try_extract_if',items
            contract='e_try_range'
        elif ctor=='Splice':
            assert actual==dict(drain='self.try_drain(range)?',replacement='replacement'),items
            contract='complete_splice'
        elif ctor=='IntoIter':
            assert fn=='into_iter',items
            assert actual==dict(owner='self',span='crate::span::Span::full(back)') or actual==dict(ptr='ptr.cast()',span='crate::span::Span::full(ptr.len())',layout='layout',policy='policy',marker='PhantomData'),items
            # Issue #16: the Vec iterator literal is inside Vec<T, P, L> and needs only the Vec invariant.
            contract='owned_iterator_constructor' if 'owner' in actual else 'cursor_before_read'
        elif ctor=='CharBytes':
            assert actual==dict(iter='source.try_into_iter().map_err(InitError::Initialize)?',bytes='[0;4]',position='0',len='0'),items
            contract='utf8_byte_cursor'
        elif ctor=='Writer':
            assert actual==dict(owner='guard.owner',error='None'),items
            contract='extend_operation'
        elif ctor in ('Take','FromStd','FromResults'):
            assert set(actual)<= {'iter','remaining'},items
            if ctor=='Take':assert actual['remaining']=='Checked::new(count)',items
            assert {r['file'] for r in items}=={'src/iter.rs'} and 'unsafe' not in (Path(root)/'src/iter.rs').read_text(),items
            contract='safe_iterator_state'
        elif ctor in ('Pinned','Self') and ctx in ('Box','Pinned'):
            assert set(actual)=={'inner'},items
            contract='transferred_credit'
        elif ctor=='CallRelease':
            # Built only inside the safe library function call_with (owner decisions of
            # 2026-12-01: CallRelease::new removed, then into_call_parts replaced).
            assert (f,ctx,fn)==('src/boxed/call.rs','','call_with') and actual==dict(policy='policy',bytes='bytes'),items
            contract='transferred_credit'
        else:raise AssertionError(('unbound state constructor',items))
        for row in items:bindings.append(dict(site=row,contract=proof(contract),role='state-construction'))
    # Close the entry conditions of the two private capacity helpers. All other
    # public numeric operations accept arbitrary words and return a refusal.
    helper_expected={
      ('src/vec.rs','grow'):['self.grow_to(needed,exact)'],
      ('src/vec.rs','reserve_length'):['self.grow_to(needed,false)'],
      ('src/vec.rs','grow_to'):['self.resize_storage(cap)'],
      ('src/vec.rs','try_shrink_to'):['self.resize_storage(cap)'],
    }
    helper_seen={}
    for row in rows:
        if row['kind']!='private_helper':continue
        key=(row['file'],row['function']);assert key in helper_expected,('unbound private-capacity caller',row)
        n=helper_seen.get(key,0);expected=helper_expected[key]
        assert n<len(expected) and canonical(row['expression'])==expected[n],('private helper argument mismatch',row)
        helper_seen[key]=n+1
        bindings.append(dict(site=row,contract=proof('memory_reserve' if row['detail']['method']=='grow_to' else 'resized_owner'),role='private-helper'))
    for key,expected in helper_expected.items():assert helper_seen.get(key)==len(expected),('missing helper caller',key)

    # These phase facts are producer postconditions, not fresh assumptions at a
    # memory call. Check the real producer/branch and reject variable shadowing.
    from verify_edit_loops import block
    def body(file,marker):return compact(re.sub(r'//[^\n]*','',block((root/file).read_text(),marker)))
    v=(root/'src/vec.rs').read_text()
    assert body('src/vec.rs','fn grow(')=='letneeded=required_len(self.len.get(),additional,self.max_len())?;self.grow_to(needed,exact)'
    shrink=body('src/vec.rs','pub fn try_shrink_to(')
    assert 'letcap=self.len.get().max(minimum_capacity);ifcap<self.cap.get(){self.resize_storage(cap)?;}' in shrink
    # The exchange of the storage words is modeled whole by exchanged_owners:
    # the refusals, the reservation in the other owner and the three swaps.
    assert body('src/vec.rs','pub(crate) fn try_reuse_larger_buffer(')==EXCHANGE,'unbound owner exchange'
    array=body('src/vec/convenience.rs','pub fn try_from_array_in')
    assert 'letmutresult=Self::empty(policy,limit);' in array and 'result.try_reserve_exact(N)' in array,'unbound array reservation'
    imported=body('src/vec/ownership.rs','pub fn from_boxed_slice(')
    assert 'letlen=source.len();' in imported and 'letcapacity=crate::capacity::Capacity::for_slice(source.as_slice(),usize::MAX);' in imported
    for method,argument in [('try_init_slice_in','len'),('try_copy_from_slice_in','source.len()'),
                            ('try_new_uninit_slice_in','len'),('try_new_zeroed_slice_in','len')]:
        source=body('src/boxed/slice.rs','pub fn '+method)
        assert 'letlayout=crate::layout::array::<T>('+argument+')' in source,('unbound allocated extent',method)
        assert source.count('letlayout=')==1,('shadowed allocation layout',method)
    reserve=body('src/boxed/buffer.rs','fn reserve(')
    assert 'letlayout=crate::layout::array::<T>(proposed)?;' in reserve and reserve.count('letlayout=')==1
    finish=body('src/boxed/buffer.rs','fn finish(')
    assert 'ifself.cap.get()!=self.len.get(){letlayout=crate::layout::array::<T>(self.len.get())?;' in finish
    assert finish.count('self.cap.get()')==1 and finish.count('letlayout=')==1
    adopt=body('src/boxed/owned.rs','pub fn try_from_std_in(')
    assert 'letlayout=Layout::for_value(value.as_ref());' in adopt and adopt.count('letlayout=')==1
    adopt_slice=body('src/boxed/slice.rs','pub fn try_from_std_vec_in(')
    assert 'letlen=value.len();' in adopt_slice and 'letold=matchcrate::layout::array::<T>(value.capacity())' in adopt_slice
    assert 'letnew=matchcrate::layout::array::<T>(len)' in adopt_slice
    exported=body('src/vec/ownership.rs','pub fn into_std(')
    assert 'letbytes=self.layout().size();' in exported and exported.count('letbytes=')==1
    lend=body('src/boxed/call.rs','pub fn call_with<')
    assert lend.startswith('letbytes=Box::allocation_layout(&this).size();let(ptr,policy)=Box::into_raw_parts(this);let_release=CallRelease{policy,bytes};'),'unbound call release bytes'
    assert lend.count('letbytes=')==1 and lend.count('CallRelease{')==1,'shadowed call release bytes'
    # The release is a named local declared before the call: it drops after call(owner).
    assert lend.endswith('call(owner)') and lend.count('_release')==1,'call release order changed'
    call=compact((root/'src/boxed/call.rs').read_text())
    assert 'let__value=$value;' in call and 'match($($done,)*){($($name,)*)=>$crate::boxed::call_with($value,move|__owner|{' in call,'call release order changed'
    # The sealed built-in policies and scoped references retain their identity. A new policy implementation
    # must establish its own fixed-limit/accounting-identity contract.
    budget=(root/'src/budget.rs').read_text()
    assert 'letavailable=budget_numeric::reserve(self.available(#[cfg(verus_keep_ghost)]g,),bytes,)?;' in compact(budget),'unbound local admission result'
    assert compact(block(budget,'mod sealed'))=='pubtraitSealed{}implSealedforsuper::Budget<\'_>{}implSealedforsuper::Unmetered{}#[cfg(feature="alloc")]implSealedforsuper::OwnedBudget{}#[cfg(all(feature="alloc",target_has_atomic="ptr"))]implSealedforsuper::OwnedConcurrentBudget{}impl<P:super::AllocationPolicy>Sealedfor&P{}#[cfg(target_has_atomic="ptr")]implSealedforsuper::ConcurrentBudget<\'_>{}'
    limited_policy=budget[budget.index("impl AllocationPolicy for Budget<'_>"):]
    unmetered_policy=budget[budget.index('impl AllocationPolicy for Unmetered'):]
    assert compact(block(limited_policy,'fn budget('))=='match*self{Budget::Limited(b)=>Accounting::Local(b),Budget::Unmetered=>Accounting::Unmetered,}','allocation policy identity changed'
    assert compact(block(unmetered_policy,'fn budget('))=='Accounting::Unmetered','unmetered policy changed'
    assert compact(block(v,'mod sealed'))=='#[cfg(verus_keep_ghost)]usevstd::prelude::*;#[cfg_attr(verus_keep_ghost,verus_verify)]pubtraitSealed{}#[cfg_attr(verus_keep_ghost,verus_verify)]implSealedforsuper::Unlimited{}#[cfg_attr(verus_keep_ghost,verus_verify)]implSealedforsuper::LengthLimit{}'
    unlimited_impl=v[v.index('impl LengthPolicy for Unlimited'):]
    assert compact(block(unlimited_impl,'fn max_len(self)'))=='usize::MAX'
    length_impl=v[v.index('impl LengthPolicy for LengthLimit'):]
    assert compact(block(length_impl,'fn max_len(self)'))=='self.0'
    for getter,value in [('len','self.len.get()'),('capacity','self.cap.get()'),('max_len','self.limit.max_len()')]:
        assert body('src/vec.rs','pub fn '+getter+'(&self)')==value,('unbound Vec getter',getter)
    # Primitive bulk cloning delegates to the already proved Copy append. No
    # callback success can publish an uninitialized prefix. Other user TryClone
    # implementations remain returning-callback contracts, as for clone_into.
    cloning=(root/'src/clone.rs').read_text()
    hooks=list(re.finditer(r'fn\s+try_extend_vec\s*<',cloning))
    assert len(hooks)==3, 'bulk clone hook set changed'
    hook_bodies=[compact(block(cloning[m.start():],'fn try_extend_vec')) for m in hooks]
    assert hook_bodies==['None','Some(destination.try_extend_copy(source))','Some(destination.try_extend_copy(source))'], 'bulk clone hook changed'
    dispatch=body('src/vec.rs','pub fn try_extend_cloned')
    assert dispatch.startswith('letend=required_len(self.len.get(),source.len(),self.max_len())?;ifletSome(result)=T::try_extend_vec(source,self){returnresult;}'), 'bulk clone dispatch changed'
    bindings.append(dict(site=dict(file='src/clone.rs',function='try_extend_vec'),
        contract=proof('commit_reserved_owner'),role='safe-bulk-clone-dispatch'))
    capacity=(root/'src/capacity.rs').read_text()
    assert compact(block(capacity,'fn get(self)'))=='self.count.get()'
    slices=(root/'src/boxed/slice.rs').read_text()
    assert compact(block(slices,'pub fn len(&self)'))=='self.ptr.len()'
    boxed=(root/'src/boxed.rs').read_text()
    assert 'letlayout=Layout::for_value(self.as_ref());' in compact(block(boxed[boxed.index('Drop for Box'):],'fn drop('))
    assert 'letlayout=Layout::for_value(self.as_slice());' in compact(block(slices[slices.index('IntoIterator for Box'):],'fn into_iter('))
    for row in unsafe_rows:
        if row['kind']!='unsafe_block':continue
        containing=[r for r in rows if r['kind']=='body' and r['file']==row['file']
            and r['context']==row['context'] and r['function']==row['function']
            and (r['line'],r['column'])<=(row['line'],row['column'])
            and (row['end_line'],row['end_column'])<=(r['end_line'],r['end_column'])]
        assert len(containing)==1,('missing caller body',row)
        source=canonical(containing[0]['expression']);fn=row['function'];f=row['file']
        if fn in ('next','next_back') and 'self.span.' in compact(row['expression']):
            producer='self.span.'+('next_back' if fn=='next_back' else 'next')+'()?'
            assert re.search(r'let(?:i|index)='+re.escape(producer)+';',source),('unbound span index producer',row)
            assert len(re.findall(r'let(?:i|index)=',source))==1,('shadowed span index',row)
        if f=='src/vec/edit.rs' and fn=='fmt':
            assert 'ifself.state.read()<self.state.end(){' in source,('missing extraction peek guard',row)
        if f=='src/vec/convenience.rs' and fn=='try_push_mut':
            assert 'letindex=self.len.get();self.try_push(value)?;' in source and source.count('letindex=')==1
        if f=='src/vec/convenience.rs' and fn=='try_insert_mut':assert 'self.try_insert(index,value)?;' in source
        if fn=='try_into_array':
            expected='self.len.get()!=N' if f=='src/vec/convenience.rs' else 'self.len()!=N'
            assert 'if'+expected+'{' in source,('missing checked array length',row)
    # Every unsafe site must be routed. Numeric sites select the actual scalar
    # proof; representation-only sites use the typed-layout/ownership boundary.
    for row in unsafe_rows:
        if row['kind'] not in ('unsafe_block','macro_unsafe_block'):continue
        f,fn=row['file'],row['function'];group=row.get('group','')
        if (f,fn) in WRITES:contract=WRITES[(f,fn)][0]
        # Issue #16, group A (applied by precedent on 2026-12-10): four unsafe blocks whose premise is
        # one item of the trust boundary. try_copy_slice_from keeps its inventory group G05; only its
        # contract changes. Each block must be the pinned one (premise_status.TRUST_TEXT pins the bodies).
        elif (f,fn)==('src/clone.rs','try_copy_slice_from'):
            assert group=='G05' and compact(row['context']).startswith('[T;N]'),('unbound array slice block',row)
            contract='array_slice_trust_caller'
        elif (f,fn)==('src/clone.rs','try_copy_slice'):contract='copy_slice_trust_caller'
        elif (f,fn)==('src/clone.rs','array_from_fn') and 'prefix::initialize(' in compact(row['expression']):
            contract='local_array_initialize_caller'
        elif (f,fn)==('src/init.rs','from_raw'):contract='init_from_raw_caller'
        # Coordinator acceptance of 2026-12-17 (scripts/fresh_allocation.py): the fresh storage::allocate
        # pointer handed to InitSlot::new / prefix::initialize at exactly two pinned sites.
        elif (f,fn) in FRESH_SITES and compact(row['expression'])==FRESH_SITES[(f,fn)]['call']:
            contract=FRESH_SITES[(f,fn)]['contract']
        # Owner decision of 2026-12-17: the four get_unchecked rows of the [T; N] clones (scripts/pinned_chain.py).
        elif f=='src/clone.rs' and fn in ('try_clone','try_clone_into','try_clone_in','try_clone_into_in') \
                and compact(row['context']).startswith('[T;N]') and compact(row['expression'])=='unsafe{self.get_unchecked(i)}':
            contract='pinned_index_chain'
        elif group in ('G10','G11','G12','G09','G05'):contract='transferred_credit'
        elif f=='src/vec/edit.rs' and fn=='fill':contract='splice_fill_loop'
        elif f=='src/vec/edit.rs':
            contract='extraction_before_move' if row['context'].startswith('ExtractIf') else 'compaction_before_move' if row['context'].startswith('Compact') else 'cursor_before_read'
        # Issue #16: the methods of the Vec iterator have their own contract, the pair invariant of that iterator.
        elif f=='src/vec/ownership.rs' and fn in ('next','next_back','drop','as_slice','as_mut_slice'):
            assert compact(row['context']).startswith('IntoIter<T,'),('unbound iterator method',row)
            contract='owned_iterator_cursor'
        elif f=='src/boxed/slice.rs' and fn in ('next','next_back','drop','as_slice','as_mut_slice'):contract='cursor_before_read'
        elif f=='src/vec/ownership.rs' and fn=='try_clone_in':contract='prefix_storage_connection'
        elif f=='src/storage.rs':contract='allocation_credit' if fn=='allocate_impl' else 'released_credit' if fn=='deallocate' else 'reallocation_credit'
        elif f=='src/capacity.rs':contract='capacity_bytes'
        elif f=='src/init/collection.rs':contract='buffer_span'
        # Owner decision 8ade2a6: the unsafe blocks of the InitSlot and Prefix bodies (exact contexts).
        elif f=='src/init.rs' and fn in ('write','get','drop') and compact(row['context'])=="InitSlot<'_,T>":contract='init_slot_owner'
        elif f=='src/init/prefix.rs' and ((fn=='drop' and compact(row['context'])=='Prefix<T>') or (fn=='initialize_one' and not row['context'])):
            contract='prefix_owner'
        elif f in ('src/clone.rs','src/init.rs','src/init/prefix.rs'):contract='prefix_storage_connection'
        elif f in ('src/boxed.rs','src/boxed/owned.rs','src/boxed/slice.rs'):contract='boxed_to_owner'
        elif f=='src/boxed/buffer.rs':contract='buffer_finish' if fn=='finish' else 'buffer_collect'
        # Issue #16: the release in the local guard `Allocation` of `Drop for Vec` is not in a function of Vec<T, P, L>.
        elif f=='src/vec.rs' and fn=='drop' and compact(row['context']).startswith('Allocation'):contract='owner_storage_release'
        elif f in ('src/vec.rs','src/vec/convenience.rs'):contract='checked_index_before_access' if fn=='try_extend_cloned' and 'copy_nonoverlapping' in row['expression'] else 'initialized_operation' if fn in ('try_extend_cloned','try_clone_in') else 'spare_view_before_slice' if fn in ('spare_capacity_mut','split_at_spare_mut') else 'checked_index_before_access'
        else:raise AssertionError(('unbound unsafe caller',row))
        bindings.append(dict(site=row,contract=proof(contract),role='typed-memory-boundary'))
    return dict(bindings=bindings,state_writes=sum(x['role']=='state-publication' for x in bindings),
                state_lends=sum(x['role']=='state-lend' for x in bindings),
                # Recorded by the scanner and bound to no contract: mutable borrows
                # of fields that are not owner words, per area.
                unbound_field_borrows=other_borrows,
                constructor_fields=sum(x['role']=='state-construction' for x in bindings),
                unsafe_callers=sum(x['role']=='typed-memory-boundary' for x in bindings),
                boundary='Source-projection numeric/guard certificate under valid typed storage, allocator, safe Rust ownership and explicit public-unsafe/callback contracts; not a Rust provenance theorem.')


def inventory(root,out):
    root=Path(root);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    with (out/'state-parser.log').open('w') as log:
        subprocess.run(['cargo','build','--locked','--offline','--manifest-path',str(ROOT/'tools/panic-audit/Cargo.toml'),
                        '--bin','state_sites','--target-dir',str(ROOT/'target/panic-inventory')],cwd=ROOT,stdout=log,stderr=log,check=True)
    files=sorted(str(p.relative_to(root)) for p in (root/'src').rglob('*.rs') if not p.name.endswith('proofs.rs'))
    rows=json.loads(subprocess.check_output([str(scanner('state_sites')),*files],cwd=root,text=True))
    (out/'state-sites.json').write_text(json.dumps(rows,indent=2)+'\n')
    return rows
