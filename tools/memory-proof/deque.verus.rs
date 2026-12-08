// Maintained callers for the ring buffer. Each function calls the product
// kernels in src/deque/geometry.rs and the bounded add/sub with the arguments
// of the product body named in scripts/deque_callers.py and proves the
// physical range used there. `zst` stands for `size_of::<T>() == 0`.
// Stated premise of every caller: the owner state satisfies `ring`.
// Each pointer operation of those bodies is passed to the storage model
// (storage.verus.rs, placed in front of this file by storage_kernel.py), whose
// postcondition is the documented condition of the core call. Stated premises:
// `s` is a `raw_valid` storage of the ring capacity; a borrowed source slice is
// a `raw_valid` storage of its own length, of the same element type and
// `apart` from the ring storage; so is the storage of another owner.
// The callers the product enters with an owner (issue #16, rule A) require
// only the closed VecDeque invariant over the words of that owner at entry
// (`len <= cap <= limit`, the byte bound, `ring_head`) and the storage pairing
// of rule B (`paired_storage`); they model the guards of the product body and
// derive `raw_valid` and `ring` (`closed_ring`) before calling the callers
// below them, which keep the `raw_valid`/`ring` form.
use vstd::prelude::*;
verus! {
// Rule B (issue #16; approved by the owner on 2026-11-28), repeated from the
// heap model (compared as text by scripts/local_acceptance.py).
spec fn from_allocation(s:RawStorage)->bool {
    s.base>0 && s.base as int%s.align as int==0
        && s.base as int+s.cap as int*s.size as int<=usize::MAX as int
}
spec fn paired_storage(s:RawStorage,cap:usize,size:usize)->bool {
    s.cap==cap && s.size==size && is_pow2(s.align as int) && s.align>0
        && s.size as int%s.align as int==0
        && if cap==0 || size==0 { s.base==s.align } else { from_allocation(s) }
}
proof fn paired_raw(s:RawStorage,cap:usize,size:usize)
    requires paired_storage(s,cap,size),byte_valid(cap,size),
    ensures raw_valid(s),s.cap==cap,size==0 || cap<=isize::MAX,
{
    if cap==0 || size==0 {
        lemma_fundamental_div_mod(s.align as int,s.align as int);
        assert(cap as int*size as int==0) by(nonlinear_arith) requires cap==0 || size==0;
    }
    assert(size==0 || cap as int<=cap as int*size as int) by(nonlinear_arith) requires size>=0,cap>=0;
}
// The head conjunct of the closed VecDeque invariant (`closure_invariant` in
// src/deque/closure_proofs.rs): zero for a zero-sized element or an empty
// capacity, below the capacity otherwise.
spec fn ring_head(head:usize,cap:usize,size:usize)->bool {
    if size==0 || cap==0 { head==0 } else { head<cap }
}
// The invariant of the Drain guard (issue #16, guard induction): the span
// lies inside the drained range `start..end`, and the range and the retained
// tail lie inside the capacity. The owner it borrows has length `start`.
spec fn drain_guard(start:usize,end:usize,tail:usize,cap:usize,span:crate::span::Span)->bool {
 span.wf() && start<=span@.front && span@.back<=end && end as int+tail as int<=cap as int
}
// A comparison or predicate oracle without a precondition: the value at
// `index` of an arbitrary sequence (2, "equal", or false past its end).
fn reply_of(o:&[u8],index:usize)->u8 {
    if index<o.len() { o[index] } else { 2 }
}
fn keep_of(o:&[bool],index:usize)->bool {
    if index<o.len() { o[index] } else { false }
}
// `ptr.add(physical)` and the access to that one slot.
fn deque_slot_caller(s:RawStorage,physical:usize,cap:usize)->(address:usize)
 requires raw_valid(s),s.cap==cap,physical<cap,
 ensures doc_ptr_add(allocation_of(s),s.base,physical,s.size),
{
 let _start=offset_storage(s,physical);
 slice_caller(s,physical,1)
}
pub open spec fn ring(head:usize,len:usize,cap:usize,zst:bool)->bool {
 len<=cap && (cap==0 ==> head==0) && (cap>0 ==> head<cap)
 && (!zst ==> cap<=isize::MAX) && (zst ==> head==0)
}
// The closed owner invariant and the pairing give the storage and ring
// premises of the callers below.
proof fn closed_ring(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures raw_valid(s),s.cap==cap,ring(head,len,cap,size==0),
{
 paired_raw(s,cap,size);
}
// VecDeque::physical restated; the product body is compared as text.
fn deque_physical(head:usize,index:usize,cap:usize,zst:bool)->(out:usize)
 requires zst || (cap>0 && cap<=isize::MAX && head<cap && index<=cap),
 ensures zst ==> out==0,!zst ==> out<cap,
    !zst ==> (head as int+index as int==out as int || head as int+index as int==out as int+cap as int),
{
 if zst {
  0
 } else {
  crate::deque::geometry::allocated_physical(head,index,cap)
 }
}
// as_slices, as_mut_slices and Drop: the two initialized segments.
fn deque_slices_caller(s:RawStorage,head:usize,len:usize,cap:usize,zst:bool)->(out:(usize,usize))
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),
 ensures head+out.0<=cap,out.1<=cap,out.0+out.1==len,
{
 let (a,b)=crate::deque::geometry::split(head,len,cap);
 // `from_raw_parts(ptr.add(head), a)` and `from_raw_parts(ptr, b)`.
 let _first=offset_storage(s,head);
 let _front=slice_caller(s,head,a);
 let _back=slice_caller(s,0,b);
 (a,b)
}
// get, get_mut and swap: a checked logical index.
fn deque_get_caller(s:RawStorage,head:usize,index:usize,len:usize,cap:usize,zst:bool)->(out:usize)
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),index<len,
 ensures out<cap,zst ==> out==0,
{
 let out=deque_physical(head,index,cap,zst);
 let _slot=deque_slot_caller(s,out,cap);
 out
}
// front, front_mut and try_push_front_mut: the head of a nonempty ring.
fn deque_front_caller(s:RawStorage,head:usize,len:usize,cap:usize,zst:bool)->(out:usize)
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),len>0,
 ensures out==head,out<cap,zst ==> out==0,
{
 let _slot=deque_slot_caller(s,head,cap);
 head
}
// try_push_back after the capacity test (and growth) left a free slot;
// try_push_back_mut reads the same slot back through the new length.
fn deque_push_back_caller(s:RawStorage,head:usize,len:usize,cap:usize,zst:bool)->(out:(usize,usize))
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),len<cap,
 ensures out.1==len+1,out.1<=cap,zst ==> out.0==0,!zst ==> out.0<cap,
{
 let slot=deque_physical(head,len,cap,zst);
 let next=crate::arithmetic::bounded::wrapping_add(len,1);
 let last=crate::arithmetic::bounded::wrapping_sub(next,1);
 let again=deque_physical(head,last,cap,zst);
 assert(again==slot);
 // `slot(len).write(value)` and the reference read back through the new length.
 let _written=deque_slot_caller(s,slot,cap);
 (slot,next)
}
// try_push_front after the capacity test.
fn deque_push_front_caller(s:RawStorage,head:usize,len:usize,cap:usize,zst:bool)->(out:(usize,usize))
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),len<cap,
 ensures out.1==len+1,ring(out.0,out.1,cap,zst),
{
 let mut head=head;
 if !zst {
  head=crate::deque::geometry::retreat(head,1,cap);
 }
 // `ptr.add(head).write(value)` at the published head.
 let _written=deque_slot_caller(s,head,cap);
 (head,crate::arithmetic::bounded::wrapping_add(len,1))
}
// pop_front: the product asserts `spare` to the optimizer unchecked.
fn deque_pop_front_caller(s:RawStorage,head:usize,len:usize,cap:usize,zst:bool)->(out:(usize,usize,usize))
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),len>0,
 ensures out.0==head,ring(out.1,out.2,cap,zst),out.2<cap,
{
 let old_head=head;
 let len=crate::deque::geometry::after_pop(len,cap);
 let mut head=head;
 if !zst {
  head=crate::deque::geometry::allocated_physical(head,1,cap);
 }
 let spare=len<cap;
 assert(spare);
 // `ptr.add(old_head).read()`.
 let _read=deque_slot_caller(s,old_head,cap);
 (old_head,head,len)
}
// pop_back and the dropping loop of truncate.
fn deque_pop_back_caller(s:RawStorage,head:usize,len:usize,cap:usize,zst:bool)->(out:(usize,usize))
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),len>0,
 ensures out.1+1==len,out.1<cap,zst ==> out.0==0,!zst ==> out.0<cap,
{
 let last=crate::deque::geometry::after_pop(len,cap);
 let spare=last<cap;
 assert(spare);
 let slot=deque_physical(head,last,cap,zst);
 // `slot(last).read()`.
 let _read=deque_slot_caller(s,slot,cap);
 (slot,last)
}
// make_contiguous: every copy and slice of each rotation kind, and the final
// slice at the published head.
fn deque_contiguous_caller(s:RawStorage,head:usize,len:usize,cap:usize,zst:bool)->(out:usize)
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),
 ensures out+len<=cap,ring(out,len,cap,zst),
{
 let (a,b)=crate::deque::geometry::split(head,len,cap);
 let kind=crate::deque::geometry::contiguous_kind(head,len,cap);
 let mut head=head;
 if kind!=0 {
  let free=crate::arithmetic::bounded::wrapping_sub(cap,len);
  if kind==1 {
   // `copy(p, p.add(a), b)`, `copy_nonoverlapping(p.add(head), p, a)`.
   overlapping_copy_caller(s,0,a,b);
   unordered_nonoverlap_caller(s,head,0,a);
   head=0;
  } else if kind==2 {
   // `copy(p.add(head), p.add(b), a)`, `copy_nonoverlapping(p, p.add(b + a), b)`.
   overlapping_copy_caller(s,head,b,a);
   let third=crate::arithmetic::bounded::wrapping_add(b,a);
   unordered_nonoverlap_caller(s,0,third,b);
   head=b;
  } else if kind==3 {
   if free!=0 {
    // `copy(p, p.add(free), b)`.
    overlapping_copy_caller(s,0,free,b);
   }
   // `from_raw_parts_mut(p.add(free), len).rotate_left(b)`.
   let _rotated=slice_caller(s,free,len);
   assert(b<=len);
   head=free;
  } else {
   if free!=0 {
    // `copy(p.add(head), p.add(b), a)`.
    overlapping_copy_caller(s,head,b,a);
   }
   // `from_raw_parts_mut(p, len).rotate_right(a)`.
   let _rotated=slice_caller(s,0,len);
   assert(a<=len);
   head=0;
  }
 }
 // `from_raw_parts_mut(ptr.add(head), len)` at the published head.
 let _start=offset_storage(s,head);
 let _whole=slice_caller(s,head,len);
 head
}
// normalize: the contiguous ring is moved to offset zero.
fn deque_normalize_caller(s:RawStorage,head:usize,len:usize,cap:usize,zst:bool)
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),
{
 let head=deque_contiguous_caller(s,head,len,cap,zst);
 if head!=0 {
  // `copy(ptr.add(head), ptr, len)`.
  overlapping_copy_caller(s,head,0,len);
 }
}
// try_shrink_to: the move decision, the published head and the restoration
// after a refused reallocation (the old capacity is still owned).
pub open spec fn shrink_target(min:usize,len:usize)->usize { if min>len {min} else {len} }
fn deque_shrink_caller(s:RawStorage,head:usize,len:usize,cap:usize,min:usize,refused:bool)->(out:usize)
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,false),
 ensures shrink_target(min,len)>=cap || refused ==> out==head,
  shrink_target(min,len)<cap && !refused ==> ring(out,len,shrink_target(min,len),false),
{
 let new=if min>len {min} else {len};
 if new>=cap {
  return head;
 }
 let (a,b)=crate::deque::geometry::split(head,len,cap);
 let moved=head>crate::arithmetic::bounded::wrapping_sub(new,len);
 if moved {
  deque_normalize_caller(s,head,len,cap,false);
 }
 if refused {
  if moved {
   if b==0 {
    // `copy(ptr, ptr.add(head), len)`.
    overlapping_copy_caller(s,0,head,len);
   } else {
    // `from_raw_parts_mut(ptr, len).rotate_left(a)`, `copy(ptr.add(b), ptr.add(head), a)`.
    let _rotated=slice_caller(s,0,len);
    assert(a<=len);
    overlapping_copy_caller(s,b,head,a);
   }
  }
  // `self.head = Checked::new(head)`, or the head left unchanged.
  head
 } else if moved || len==0 {
  // `if moved || len == 0 { self.head = Checked::new(0) }`.
  0
 } else {
  head
 }
}
// grow: relocation of the wrapped ring inside the larger allocation.
// `n` is the storage returned by the reallocation, of the new capacity.
fn deque_grow_caller(n:RawStorage,head:usize,len:usize,old:usize,new:usize)->(out:usize)
 requires raw_valid(n),n.cap==new,ring(head,len,old,false),old>0,old<new,new<=isize::MAX,
 ensures ring(out,len,new,false),
{
 let moved=crate::deque::geometry::grown_head(head,len,old,new);
 let (a,b)=crate::deque::geometry::split(head,len,old);
 if b>0 {
  if moved==head {
   // `copy_nonoverlapping(ptr, ptr.add(old), b)`.
   unordered_nonoverlap_caller(n,0,old,b);
  } else {
   // `copy(ptr.add(head), ptr.add(moved), a)`.
   overlapping_copy_caller(n,head,moved,a);
  }
 }
 moved
}
// copy_ring: chunked movement between two physical positions of a sized ring.
fn deque_copy_ring_caller(s:RawStorage,src:usize,dst:usize,count:usize,cap:usize,backward:bool)
 requires raw_valid(s),s.cap==cap,cap>0,src<cap,dst<cap,count<=cap,
{
 if count==0 || src==dst {
  return;
 }
 let mut src=src;let mut dst=dst;let mut count=count;
 if backward {
  src=crate::deque::geometry::physical(src,count,cap);
  dst=crate::deque::geometry::physical(dst,count,cap);
  while count!=0
   invariant cap>0,src<=cap,dst<=cap,count<=cap,raw_valid(s),s.cap==cap,
   decreases count,
  {
   let (chunk,next_src,next_dst,left)=crate::deque::geometry::backward_chunk(src,dst,count,cap);
   src=next_src;
   dst=next_dst;
   // `copy(p.add(src), p.add(dst), chunk)`.
   overlapping_copy_caller(s,src,dst,chunk);
   count=left;
  }
 } else {
  while count!=0
   invariant cap>0,src<cap,dst<cap,count<=cap,raw_valid(s),s.cap==cap,
   decreases count,
  {
   let (chunk,next_src,next_dst,left)=crate::deque::geometry::forward_chunk(src,dst,count,cap);
   // `copy(p.add(src), p.add(dst), chunk)`.
   overlapping_copy_caller(s,src,dst,chunk);
   count=left;
   src=next_src;
   dst=next_dst;
  }
 }
}
// try_insert_mut after the reservation left a free slot.
fn deque_insert_caller(s:RawStorage,head:usize,index:usize,len:usize,cap:usize,zst:bool)->(out:(usize,usize))
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),index<=len,len<cap,
 ensures out.1==len+1,ring(out.0,out.1,cap,zst),
{
 let tail=crate::arithmetic::bounded::wrapping_sub(len,index);
 let mut head=head;
 if index<tail {
  if !zst {
   head=crate::deque::geometry::retreat(head,1,cap);
  }
  let from=deque_physical(head,1,cap,zst);
  let to=deque_physical(head,0,cap,zst);
  if !zst {
   deque_copy_ring_caller(s,from,to,index,cap,false);
  }
 } else {
  let from=deque_physical(head,index,cap,zst);
  let to=deque_physical(head,crate::arithmetic::bounded::wrapping_add(index,1),cap,zst);
  if !zst {
   deque_copy_ring_caller(s,from,to,tail,cap,true);
  }
 }
 let slot=deque_physical(head,index,cap,zst);
 // `slot(index).write(value)`.
 let _written=deque_slot_caller(s,slot,cap);
 (head,crate::arithmetic::bounded::wrapping_add(len,1))
}
// remove of a checked index.
fn deque_remove_caller(s:RawStorage,head:usize,index:usize,len:usize,cap:usize,zst:bool)->(out:(usize,usize))
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),index<len,
 ensures out.1+1==len,ring(out.0,out.1,cap,zst),
{
 let tail=crate::arithmetic::bounded::wrapping_sub(crate::arithmetic::bounded::wrapping_sub(len,index),1);
 // `slot(index).read()`.
 let _slot=deque_get_caller(s,head,index,len,cap,zst);
 let mut head=head;
 if index<tail {
  let from=deque_physical(head,0,cap,zst);
  let to=deque_physical(head,1,cap,zst);
  if !zst {
   deque_copy_ring_caller(s,from,to,index,cap,true);
   head=crate::deque::geometry::allocated_physical(head,1,cap);
  }
 } else {
  let from=deque_physical(head,crate::arithmetic::bounded::wrapping_add(index,1),cap,zst);
  let to=deque_physical(head,index,cap,zst);
  if !zst {
   deque_copy_ring_caller(s,from,to,tail,cap,false);
  }
 }
 (head,crate::arithmetic::bounded::wrapping_sub(len,1))
}
// rotate_left and rotate_right for a sized ring after their early returns.
fn deque_rotate_caller(s:RawStorage,head:usize,n:usize,len:usize,cap:usize,right:bool)->(out:usize)
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,false),0<n,n<len,
 ensures ring(out,len,cap,false),
{
 let other=crate::arithmetic::bounded::wrapping_sub(len,n);
 if !right {
  if len!=cap {
   deque_copy_ring_caller(s,deque_physical(head,0,cap,false),deque_physical(head,len,cap,false),n,cap,false);
  }
  crate::deque::geometry::allocated_physical(head,n,cap)
 } else {
  let moved=crate::deque::geometry::retreat(head,n,cap);
  if len!=cap {
   deque_copy_ring_caller(s,deque_physical(head,other,cap,false),moved,n,cap,true);
  }
  moved
 }
}
// write_slice into the free part of the ring.
fn deque_write_slice_caller(s:RawStorage,source:RawStorage,head:usize,index:usize,count:usize,cap:usize,zst:bool)
 requires raw_valid(s),s.cap==cap,raw_valid(source),source.cap==count,same_element(source,s),apart(source,s),
  zst || count==0 || (cap>0 && cap<=isize::MAX && head<cap && index<=cap && count<=cap),
{
 if count==0 || zst {
  return;
 }
 let physical=deque_physical(head,index,cap,zst);
 let room=crate::arithmetic::bounded::wrapping_sub(cap,physical);
 let first=if count<room {count} else {room};
 let rest=crate::arithmetic::bounded::wrapping_sub(count,first);
 // `copy_nonoverlapping(source.as_ptr(), ptr.add(physical), first)`,
 // `copy_nonoverlapping(source.as_ptr().add(first), ptr, count - first)`.
 let _destination=offset_storage(s,physical);
 distinct_nonoverlap_caller(source,s,0,physical,first);
 let _remaining=offset_storage(source,first);
 distinct_nonoverlap_caller(source,s,first,0,rest);
}
// try_append after the reservation: both source segments.
// `first` and `second` are the two slices returned by `other.as_slices()`.
fn deque_append_caller(s:RawStorage,first:RawStorage,second:RawStorage,head:usize,len:usize,cap:usize,a:usize,b:usize,zst:bool)->(out:usize)
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),len as int+a as int+b as int<=cap,
  raw_valid(first),first.cap==a,same_element(first,s),apart(first,s),
  raw_valid(second),second.cap==b,same_element(second,s),apart(second,s),
 ensures out==len+a+b,
{
 deque_write_slice_caller(s,first,head,len,a,cap,zst);
 let middle=crate::arithmetic::bounded::wrapping_add(len,a);
 deque_write_slice_caller(s,second,head,middle,b,cap,zst);
 crate::arithmetic::bounded::wrapping_add(len,crate::arithmetic::bounded::wrapping_add(a,b))
}
// try_split_off: the moved suffix read from the source ring and written to
// a fresh contiguous owner of at least `count` slots.
// `result` is the storage of the fresh owner.
fn deque_split_off_caller(s:RawStorage,result:RawStorage,head:usize,at:usize,len:usize,cap:usize,target:usize,zst:bool)->(out:usize)
 requires raw_valid(s),s.cap==cap,raw_valid(result),result.cap==target,same_element(s,result),apart(s,result),
  ring(head,len,cap,zst),at<=len,target>=len-at,
 ensures out==len-at,
{
 let count=crate::arithmetic::bounded::wrapping_sub(len,at);
 let pos=if count==0 {0} else {deque_physical(head,at,cap,zst)};
 let room=crate::arithmetic::bounded::wrapping_sub(cap,pos);
 let first=if count<room {count} else {room};
 let rest=crate::arithmetic::bounded::wrapping_sub(count,first);
 // `copy_nonoverlapping(ptr.add(pos), result.ptr, first)`,
 // `copy_nonoverlapping(ptr, result.ptr.add(first), count - first)`.
 let _source=offset_storage(s,pos);
 distinct_nonoverlap_caller(s,result,pos,0,first);
 let _destination=offset_storage(result,first);
 distinct_nonoverlap_caller(s,result,0,first,rest);
 count
}
// binary_search_by and partition_point, entered with the owner, for arbitrary
// callback replies (0 less, 1 greater, anything else equal).
fn deque_search_caller(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,replies:&[u8])->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out<=len,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 let zst=size==0;
 let mut left=0usize;
 let mut right=len;
 while left<right
  invariant left<=right,right<=len,ring(head,len,cap,zst),raw_valid(s),s.cap==cap,
  decreases right-left,
 {
  let mid=crate::arithmetic::bounded::wrapping_add(left,crate::arithmetic::bounded::wrapping_sub(right,left)/2);
  let _slot=deque_get_caller(s,head,mid,len,cap,zst);
  let reply=reply_of(replies,mid);
  if reply==0 {
   left=crate::arithmetic::bounded::wrapping_add(mid,1);
  } else if reply==1 {
   right=mid;
  } else {
   return mid;
  }
 }
 left
}
// try_retain_mut, entered with the owner, with the product compaction state:
// slots read and written, and the tail repair in Repair::drop. `keeps` is the
// arbitrary sequence of callback results and `stop` the turn at which the
// callback fails.
fn deque_retain_caller(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,keeps:&[bool],stop:usize)->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out<=len,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 let zst=size==0;
 let mut state=crate::compaction::Compaction::full(len);
 let mut steps=0usize;
 while steps<stop
  invariant state.wf(),state@.original==len,ring(head,len,cap,zst),raw_valid(s),s.cap==cap,
  decreases stop-steps,
 {
  steps=steps+1;
  match state.peek() {
   Some(read) => {
    let from=deque_get_caller(s,head,read,len,cap,zst);
    if keep_of(keeps,read) {
     let write=state.written();
     state.keep_live();
     if read!=write {
      let to=deque_get_caller(s,head,write,len,cap,zst);
      // `copy(p, slot(write), 1)`.
      overlapping_copy_caller(s,from,to,1);
     }
    } else {
     state.remove_live();
    }
   }
   None => {break;}
  }
 }
 if state.written()!=state.read() && state.remaining()!=0 {
  let from=deque_physical(head,state.read(),cap,zst);
  let to=deque_physical(head,state.written(),cap,zst);
  if !zst {
   deque_copy_ring_caller(s,from,to,state.remaining(),cap,false);
  }
 }
 state.restored_len()
}
// Drain::drop (Finish): the shorter initialized side is moved into the hole.
// `len` is the ring length when the drain started: `end + tail`.
fn deque_drain_drop_caller(s:RawStorage,head:usize,start:usize,end:usize,tail:usize,len:usize,cap:usize,zst:bool)->(out:(usize,usize))
 requires raw_valid(s),s.cap==cap,ring(head,len,cap,zst),start<=end,end<=len,tail==len-end,
 ensures out.1==start+tail,ring(out.0,out.1,cap,zst),
{
 let removed=crate::arithmetic::bounded::wrapping_sub(end,start);
 let mut head=head;
 if removed!=0 {
  if start<tail {
   let from=deque_physical(head,0,cap,zst);
   let to=deque_physical(head,removed,cap,zst);
   if !zst {
    deque_copy_ring_caller(s,from,to,start,cap,true);
    head=crate::deque::geometry::physical(head,removed,cap);
   }
  } else if tail!=0 {
   let from=deque_physical(head,end,cap,zst);
   let to=deque_physical(head,start,cap,zst);
   if !zst {
    deque_copy_ring_caller(s,from,to,tail,cap,false);
   }
  }
 }
 (head,crate::arithmetic::bounded::wrapping_add(start,tail))
}
// Drop of the allocation guard, built from the owner at the entry of
// VecDeque::drop: `storage::deallocate(ptr, cap.layout(), ..)`.
fn deque_deallocate_caller(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(bytes:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures doc_layout_from_size_align(bytes,s.align),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 layout_caller(s)
}
// into_vec after `normalize`, and try_from_std_in: the storage start passed to
// `Vec::from_raw_parts` (through `NonNull::new_unchecked` for the std vector).
// try_from_std_in: `s` is the storage of the `alloc::vec::Vec` that std's
// `Vec::from(VecDeque)` returns. Its validity is the trust-boundary item "values
// adopted from std satisfy the std invariants" (owner decision of 2026-12-08).
spec fn std_adopted_storage(s:RawStorage)->bool {
    raw_valid(s)
}
fn deque_raw_parts_caller(s:RawStorage)->(address:usize)
 requires std_adopted_storage(s),
 ensures doc_non_null_new_unchecked(address),
{
 representation_caller(s)
}
// write_clone_slice: `copy_nonoverlapping(source.as_ptr(), ptr.add(index), source.len())`.
fn deque_clone_slice_caller(s:RawStorage,source:RawStorage,index:usize,count:usize,cap:usize)
 requires raw_valid(s),s.cap==cap,raw_valid(source),source.cap==count,same_element(source,s),apart(source,s),
  index as int+count as int<=cap,
{
 let _destination=offset_storage(s,index);
 distinct_nonoverlap_caller(source,s,0,index,count);
}
// clone_to and try_clone_from: both source segments written from offset
// zero of storage that holds at least the source length.
fn deque_clone_slices_caller(s:RawStorage,first:RawStorage,second:RawStorage,a:usize,b:usize,cap:usize)
 requires raw_valid(s),s.cap==cap,a as int+b as int<=cap,
  raw_valid(first),first.cap==a,same_element(first,s),apart(first,s),
  raw_valid(second),second.cap==b,same_element(second,s),apart(second,s),
{
 deque_clone_slice_caller(s,first,0,a,cap);
 deque_clone_slice_caller(s,second,a,b,cap);
}
// try_extend_copy after the reservation.
fn deque_extend_copy_caller(s:RawStorage,source:RawStorage,head:usize,len:usize,count:usize,cap:usize,zst:bool)->(out:usize)
 requires raw_valid(s),s.cap==cap,raw_valid(source),source.cap==count,same_element(source,s),apart(source,s),
  ring(head,len,cap,zst),count>0,len as int+count as int<=cap,
 ensures out==len+count,
{
 if len==0 {
  deque_clone_slice_caller(s,source,0,count,cap);
 } else {
  deque_write_slice_caller(s,source,head,len,count,cap,zst);
 }
 crate::arithmetic::bounded::wrapping_add(len,count)
}
// try_resize for bitwise-clonable sized values after the reservation.
// `value` is the one-element storage of the borrowed value.
fn deque_resize_copy_caller(s:RawStorage,value:RawStorage,head:usize,len:usize,new_len:usize,cap:usize)
 requires raw_valid(s),s.cap==cap,raw_valid(value),value.cap==1,same_element(value,s),apart(value,s),
  ring(head,len,cap,false),len<new_len,new_len<=cap,
{
 let extra=crate::arithmetic::bounded::wrapping_sub(new_len,len);
 let tail=deque_physical(head,len,cap,false);
 let (first,second)=crate::deque::geometry::split(tail,extra,cap);
 let mut i=0usize;
 while i<first
  invariant i<=first,tail+first<=cap,raw_valid(s),s.cap==cap,raw_valid(value),value.cap==1,same_element(value,s),apart(value,s),
  decreases first-i,
 {
  let at=crate::arithmetic::bounded::wrapping_add(tail,i);
  // `copy_nonoverlapping(value, base.add(tail + i), 1)`.
  let _destination=offset_storage(s,at);
  distinct_nonoverlap_caller(value,s,0,at,1);
  i=i+1;
 }
 let mut i=0usize;
 while i<second
  invariant i<=second,second<=tail,tail<cap,raw_valid(s),s.cap==cap,raw_valid(value),value.cap==1,same_element(value,s),apart(value,s),
  decreases second-i,
 {
  // `copy_nonoverlapping(value, base.add(i), 1)`.
  let _destination=offset_storage(s,i);
  distinct_nonoverlap_caller(value,s,0,i,1);
  i=i+1;
 }
}
// The callers the product enters with an owner (rule A): the closed invariant
// and the pairing only. Each models its product body from the entry, with the
// guards that precede the unsafe blocks.
//
// as_slices, as_mut_slices, Drop for VecDeque (with its Tail guard) and
// IntoIter::fold: the two initialized segments of the owner at entry.
fn deque_segments_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(out:(usize,usize))
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures head+out.0<=cap,out.1<=cap,out.0+out.1==len,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 deque_slices_caller(s,head,len,cap,size==0)
}
// get and get_mut: `if index >= self.len() { return Err(Error::Bounds) }`.
fn deque_get_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,index:usize)->(out:Option<usize>)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out.is_some()==(index<len),out.is_some() ==> out.unwrap()<cap,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if index>=len {
  return None;
 }
 Some(deque_get_caller(s,head,index,len,cap,size==0))
}
// swap: `if a >= self.len() || b >= self.len() { return Err(Error::Bounds) }`,
// then `ptr::swap(self.slot(a), self.slot(b))`.
fn deque_swap_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,a:usize,b:usize)->(out:bool)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out==(a<len && b<len),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if a>=len || b>=len {
  return false;
 }
 let _first=deque_get_caller(s,head,a,len,cap,size==0);
 let _second=deque_get_caller(s,head,b,len,cap,size==0);
 true
}
// front and front_mut: `if self.is_empty() { return None }`.
fn deque_front_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(out:Option<usize>)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out.is_some()==(len>0),out.is_some() ==> out.unwrap()==head && head<cap,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if len==0 {
  return None;
 }
 Some(deque_front_caller(s,head,len,cap,size==0))
}
// pop_front: `if self.is_empty() { return None }`.
fn deque_pop_front_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(out:Option<(usize,usize,usize)>)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out.is_some()==(len>0),
  out.is_some() ==> out.unwrap().0==head && out.unwrap().2<cap && ring_head(out.unwrap().1,cap,size),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if len==0 {
  return None;
 }
 Some(deque_pop_front_caller(s,head,len,cap,size==0))
}
// pop_back: `if self.is_empty() { return None }`.
fn deque_pop_back_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(out:Option<(usize,usize)>)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out.is_some()==(len>0),out.is_some() ==> out.unwrap().1+1==len && out.unwrap().1<cap,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if len==0 {
  return None;
 }
 Some(deque_pop_back_caller(s,head,len,cap,size==0))
}
// truncate: `if len >= self.len() { return }`, the single store for values
// that need no drop, and otherwise `while self.len() > len { drop(self.pop_back()) }`.
fn deque_truncate_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,target:usize,needs_drop:bool)->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out<=len,target<len ==> out==target,target>=len ==> out==len,
{
 if target>=len {
  return len;
 }
 if !needs_drop {
  // `self.len = Checked::new(len)`.
  return target;
 }
 let mut current=len;
 while current>target
  invariant target<=current,current<=len,len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
  decreases current,
 {
  match deque_pop_back_entry(s,head,current,cap,limit,size) {
   Some(popped) => {current=popped.1;}
   None => {}
  }
 }
 current
}
// make_contiguous, entered with the owner.
fn deque_contiguous_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out+len<=cap,ring_head(out,cap,size),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 deque_contiguous_caller(s,head,len,cap,size==0)
}
// normalize, entered with the owner (from into_vec and, before any store,
// from try_shrink_to).
fn deque_normalize_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 deque_normalize_caller(s,head,len,cap,size==0)
}
// try_shrink_to: `if mem::size_of::<T>() == 0 || new >= self.capacity() { return Ok(()) }`.
fn deque_shrink_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,min:usize,refused:bool)->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures size==0 || shrink_target(min,len)>=cap || refused ==> out==head,
  size!=0 && shrink_target(min,len)<cap && !refused ==> ring(out,len,shrink_target(min,len),false),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 let new=if min>len {min} else {len};
 if size==0 || new>=cap {
  return head;
 }
 deque_shrink_caller(s,head,len,cap,min,refused)
}
// remove: `if index >= self.len() { return None }`.
fn deque_remove_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,index:usize)->(out:Option<(usize,usize)>)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out.is_some()==(index<len),
  out.is_some() ==> out.unwrap().1+1==len && ring_head(out.unwrap().0,cap,size),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if index>=len {
  return None;
 }
 Some(deque_remove_caller(s,head,index,len,cap,size==0))
}
// rotate_left: the bounds test, the early return and the delegation to
// rotate_right when the other side is shorter.
fn deque_rotate_left_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,n:usize)->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures ring_head(out,cap,size),
 decreases (if n<=len && n as int>len as int-n as int {1int} else {0int}),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if n>len {
  return head;
 }
 if n==0 || n==len || size==0 {
  return head;
 }
 let right=crate::arithmetic::bounded::wrapping_sub(len,n);
 if n>right {
  return deque_rotate_right_entry(s,head,len,cap,limit,size,right);
 }
 deque_rotate_caller(s,head,n,len,cap,false)
}
// rotate_right: symmetric.
fn deque_rotate_right_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,n:usize)->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures ring_head(out,cap,size),
 decreases (if n<=len && n as int>len as int-n as int {1int} else {0int}),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if n>len {
  return head;
 }
 if n==0 || n==len || size==0 {
  return head;
 }
 let left=crate::arithmetic::bounded::wrapping_sub(len,n);
 if n>left {
  return deque_rotate_left_entry(s,head,len,cap,limit,size,left);
 }
 deque_rotate_caller(s,head,n,len,cap,true)
}
// into_vec: `self.normalize()`, then the storage start passed to
// `Vec::from_raw_parts`.
fn deque_into_vec_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(address:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures doc_non_null_new_unchecked(address),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 deque_normalize_caller(s,head,len,cap,size==0);
 representation_caller(s)
}
// drain: the range validated by `slice::geometry::range` (through
// `vec::edit::checked_range`, whose endpoints `start` and `end` are arbitrary
// here), the span, the retained tail and the published prefix length.
fn deque_drain_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,start:usize,end:usize)->(out:Option<(usize,usize,usize,crate::span::Span)>)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
 ensures out.is_some() ==> out.unwrap().0<=len && out.unwrap().1 as int+out.unwrap().2 as int==len as int
  && drain_guard(out.unwrap().0,out.unwrap().1,out.unwrap().2,cap,out.unwrap().3),
{
 let (start,end)=match crate::slice::geometry::range(start,end,len) {
  Ok(checked) => checked,
  Err(_) => {return None;}
 };
 let span=match crate::span::Span::try_new(start,end) {
  Ok(span) => span,
  Err(_) => {return None;}
 };
 let tail=crate::arithmetic::bounded::wrapping_sub(len,end);
 // `self.len = Checked::new(start)`, then the Drain literal.
 Some((start,end,tail,span))
}
// new and empty: the constructor words `head = 0`, `len = 0` and the capacity
// of `Capacity::empty(limit)` (`usize::MAX` is the limit of `new`). No premise.
fn deque_empty_owner(limit:usize,size:usize)->(out:(usize,usize,usize))
 ensures out.0==0,out.1==0,out.1<=out.2<=limit,byte_valid(out.2,size),ring_head(out.0,out.2,size),
{
 let cap=crate::capacity::logical_capacity(size,0,limit);
 assert(cap as int*size as int==0) by(nonlinear_arith) requires cap==0 || size==0;
 (0,0,cap)
}
// The growth functions, at the point where each continues after its
// reservation (issue #16, owner decision of 2026-12-08). The local facts are
// the reservation results, proved on the product by the actual-Rust Kani
// harness `closure_reservation_establishes_the_local_facts` at `T = ()`.
//
// try_push_back and try_push_back_mut (local fact: len < cap).
fn deque_push_back_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(out:(usize,usize))
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),len<cap,
 ensures out.1==len+1,out.1<=cap,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 deque_push_back_caller(s,head,len,cap,size==0)
}
// try_push_front (local fact: len < cap).
fn deque_push_front_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(out:(usize,usize))
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),len<cap,
 ensures out.1==len+1,out.1<=cap,ring_head(out.0,cap,size),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 deque_push_front_caller(s,head,len,cap,size==0)
}
// try_push_front_mut: `self.try_push_front(value)?`, then the reference to the
// published head (local fact of the push: len < cap).
fn deque_push_front_mut_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize)->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),len<cap,
 ensures out<cap,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 let pushed=deque_push_front_caller(s,head,len,cap,size==0);
 deque_front_caller(s,pushed.0,pushed.1,cap,size==0)
}
// try_insert_mut (local facts: index <= len, len < cap).
fn deque_insert_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,index:usize)->(out:(usize,usize))
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),index<=len,len<cap,
 ensures out.1==len+1,ring_head(out.0,cap,size),
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 deque_insert_caller(s,head,index,len,cap,size==0)
}
// try_extend_copy (local facts: count > 0, len + count <= cap). `source` is
// the borrowed `values: &[T]` argument (rule C).
fn deque_extend_copy_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,source:RawStorage,count:usize)->(out:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
  raw_valid(source),source.cap==count,same_element(source,s),apart(source,s),
  count>0,len as int+count as int<=cap,
 ensures out==len+count,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 deque_extend_copy_caller(s,source,head,len,count,cap,size==0)
}
// try_resize, the bitwise branch (local facts: len < new_len, new_len <= cap).
// `value` is the one-element storage of the borrowed `value: &T` argument.
fn deque_resize_entry(s:RawStorage,head:usize,len:usize,cap:usize,limit:usize,size:usize,value:RawStorage,new_len:usize)
 requires len<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),
  raw_valid(value),value.cap==1,same_element(value,s),apart(value,s),
  len<new_len,new_len<=cap,
{
 proof { closed_ring(s,head,len,cap,limit,size); }
 if size!=0 {
  deque_resize_copy_caller(s,value,head,len,new_len,cap);
 }
}
// The Drain guard (issue #16, guard induction). Each caller requires the
// closed invariant of the borrowed owner, whose length is `start`, the
// pairing and `drain_guard`, and ensures `drain_guard` of the span it leaves.
//
// Drain::next: `self.span.next().map(|i| unsafe { self.owner.slot(i).read() })`.
fn deque_drain_next_guard(s:RawStorage,head:usize,start:usize,end:usize,tail:usize,cap:usize,limit:usize,size:usize,span:&mut crate::span::Span)->(out:Option<usize>)
 requires start<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),drain_guard(start,end,tail,cap,*old(span)),
 ensures drain_guard(start,end,tail,cap,*final(span)),
{
 let length=crate::arithmetic::bounded::wrapping_add(end,tail);
 proof { closed_ring(s,head,length,cap,limit,size); }
 match span.next() {
  Some(i) => Some(deque_get_caller(s,head,i,length,cap,size==0)),
  None => None,
 }
}
// Drain::next_back: `self.span.next_back().map(|i| unsafe { self.owner.slot(i).read() })`.
fn deque_drain_next_back_guard(s:RawStorage,head:usize,start:usize,end:usize,tail:usize,cap:usize,limit:usize,size:usize,span:&mut crate::span::Span)->(out:Option<usize>)
 requires start<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),drain_guard(start,end,tail,cap,*old(span)),
 ensures drain_guard(start,end,tail,cap,*final(span)),
{
 let length=crate::arithmetic::bounded::wrapping_add(end,tail);
 proof { closed_ring(s,head,length,cap,limit,size); }
 match span.next_back() {
  Some(i) => Some(deque_get_caller(s,head,i,length,cap,size==0)),
  None => None,
 }
}
// Debug for Drain: a copy of the span is walked with `next`; `turns` is the
// arbitrary number of entries the formatter asks for.
fn deque_drain_fmt_guard(s:RawStorage,head:usize,start:usize,end:usize,tail:usize,cap:usize,limit:usize,size:usize,span:crate::span::Span,turns:usize)
 requires start<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),drain_guard(start,end,tail,cap,span),
{
 let length=crate::arithmetic::bounded::wrapping_add(end,tail);
 proof { closed_ring(s,head,length,cap,limit,size); }
 let mut remaining=span;
 let mut turn=0usize;
 while turn<turns
  invariant drain_guard(start,end,tail,cap,remaining),length==end+tail,ring(head,length,cap,size==0),raw_valid(s),s.cap==cap,
  decreases turns-turn,
 {
  turn=turn+1;
  match remaining.next() {
   Some(i) => {let _slot=deque_get_caller(s,head,i,length,cap,size==0);}
   None => {break;}
  }
 }
}
// Drop for Drain and its Finish guard: `self.span.clear()` for values that need
// no drop, the remaining values taken with `next`, then the shorter side moved
// into the hole and the length published. `turns` bounds the values a
// destructor lets the loops take before it unwinds.
fn deque_drain_finish_guard(s:RawStorage,head:usize,start:usize,end:usize,tail:usize,cap:usize,limit:usize,size:usize,span:&mut crate::span::Span,needs_drop:bool,turns:usize)->(out:(usize,usize))
 requires start<=cap<=limit,byte_valid(cap,size),ring_head(head,cap,size),paired_storage(s,cap,size),drain_guard(start,end,tail,cap,*old(span)),
 ensures drain_guard(start,end,tail,cap,*final(span)),out.1==start+tail,out.1<=cap,ring_head(out.0,cap,size),
{
 let length=crate::arithmetic::bounded::wrapping_add(end,tail);
 proof { closed_ring(s,head,length,cap,limit,size); }
 if !needs_drop {
  span.clear();
 }
 let mut turn=0usize;
 while turn<turns
  invariant drain_guard(start,end,tail,cap,*span),length==end+tail,ring(head,length,cap,size==0),raw_valid(s),s.cap==cap,
  decreases turns-turn,
 {
  turn=turn+1;
  match span.next() {
   Some(i) => {let _slot=deque_get_caller(s,head,i,length,cap,size==0);}
   None => {break;}
  }
 }
 deque_drain_drop_caller(s,head,start,end,tail,length,cap,size==0)
}
}
fn main() {}
