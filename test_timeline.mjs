import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
const context = vm.createContext({module:{exports:{}}});
vm.runInContext(readFileSync(new URL('web/timeline.js',import.meta.url),'utf8'),context);
const {TimelineLayout: layout,LuzTimeline} = context.module.exports;
const photo=(i,day='2025-01-08',ratio=1.5)=>({id:String(i),photo_date:day,aspect_ratio:ratio});

test('day headers follow source ordering and do not repeat a day across page boundaries',()=>{
  const items=[photo(1),photo(2),photo(3,'2025-01-07')];
  assert.deepEqual(Array.from(layout.layout(items,900).rows.filter(r=>r.type==='date'),r=>r.date),['2025-01-08','2025-01-07']);
  assert.deepEqual(Array.from(layout.layout(items,900,'2025-01-08').rows.filter(r=>r.type==='date'),r=>r.date),['2025-01-07']);
});
test('portrait, landscape, unknown and extreme sizes fit without overlap at mobile and desktop widths',()=>{
  const items=Array.from({length:60},(_,i)=>photo(i,i<31?'2025-01-08':'2025-01-07',[.5,1.5,null,20,.01][i%5]));
  for(const width of [296,366,845,1200]){
    const result=layout.layout(items,width);
    const seen=[]; let bottom=0;
    for(const row of result.rows){
      assert.ok(row.top>=bottom); bottom=row.top+row.height;
      if(row.cells){let right=0;for(const cell of row.cells){assert.ok(cell.left>=right);right=cell.left+cell.width;assert.ok(right<=width+.01);seen.push(cell.index);}}
    }
    assert.deepEqual(seen,items.map((_,i)=>i));assert.ok(result.height>=bottom);
  }
});
test('100,000-photo layout and binary lookup handle every page without a full photo DOM',()=>{
  const heights=[];let count=0;
  for(let page=0;page<Math.ceil(100000/60);page++){
    const items=Array.from({length:Math.min(60,100000-page*60)},(_,i)=>photo(page*60+i,'2025-01-08',i%3?.75:1.5));
    const result=layout.layout(items,366,page?'2025-01-08':null);heights.push(result.height);count+=items.length;
  }
  const positions=layout.positions(heights);
  assert.equal(count,100000);assert.equal(positions.length,1668);
  assert.ok(positions.at(-1)<33554432);
  for(let page=0;page<heights.length;page++)assert.equal(layout.pageAt(positions,positions[page]+heights[page]/2),page);
  assert.equal(layout.pageAt(positions,-10),0);assert.equal(layout.pageAt(positions,1e9),1666);
});
test('month offsets skip empty months and locate the first matching photo',()=>{
  const result=layout.months([{month:'2026-01',count:61},{month:'2025-11',count:1000},{month:'2020-01',count:4}]);
  assert.deepEqual(Array.from(result,x=>x.offset),[0,61,1061]);
});
test('cache eviction keeps visible and viewer pages with a strict bounded working set',()=>{
  const previousWindow=context.window;context.window={scrollY:5000};
  const fake={cache:new Map(),mounted:new Map([[5,{}],[6,{}]]),viewerIndex:600,positions:layout.positions(Array(100).fill(1000)),top:()=>0};
  for(let page=0;page<100;page++)fake.cache.set(page,{items:Array(60)});
  LuzTimeline.prototype.trim.call(fake);
  assert.equal(fake.cache.size,12);assert.ok(fake.cache.has(5));assert.ok(fake.cache.has(6));assert.ok(fake.cache.has(10));
  context.window=previousWindow;
});

test('page fetch pins revision, shares requests, and rejects responses from an old scope',async()=>{
  let resolve, calls=0;
  const fake={heights:[2000,2000],cache:new Map(),flights:new Map(),failed:new Set(),scope:{source:'one'},revision:'v1',generation:1,controller:{signal:{}},schedule(){},dispose(){},put(){throw Error('stale response must not be stored')},api:async path=>{
    calls++;assert.match(path,/offset=60/);assert.match(path,/revision=v1/);return new Promise(done=>resolve=done);
  }};
  context.URLSearchParams=URLSearchParams;
  const a=LuzTimeline.prototype.get.call(fake,1),b=LuzTimeline.prototype.get.call(fake,1);
  assert.equal(calls,1);fake.generation=2;resolve({items:[photo(1)]});
  assert.equal(await a,null);assert.equal(await b,null);
});
test('revision conflict preserves current photos and stops mixing pages from different indexes',async()=>{
  const fake={heights:[2000,2000],cache:new Map([[0,{items:[photo(1)]}]]),flights:new Map(),failed:new Set(),scope:{},revision:'old',generation:1,controller:{},schedule(){},dispose(){},changed(){this.stale=true},api:async()=>{throw Object.assign(Error('changed'),{status:409})}};
  assert.equal(await LuzTimeline.prototype.get.call(fake,1),null);
  assert.equal(fake.stale,true);assert.equal(fake.cache.get(0).items[0].id,'1');
  assert.equal(await LuzTimeline.prototype.get.call(fake,1),null);
});
test('network failure becomes retryable instead of causing an automatic request loop',async()=>{
  const fake={heights:[2000],cache:new Map(),flights:new Map(),failed:new Set(),scope:{},revision:'v1',generation:1,controller:{},schedule(){},dispose(){},api:async()=>{throw TypeError('offline')}};
  assert.equal(await LuzTimeline.prototype.get.call(fake,0),null);
  assert.ok(fake.failed.has(0));assert.equal(fake.flights.size,0);
});
test('closing a viewer during a page request cannot reopen it when the request finishes',async()=>{
  let resolve,opened=false;
  const fake={generation:1,get:()=>new Promise(done=>resolve=done),onOpen:()=>opened=true};
  const promise=LuzTimeline.prototype.open.call(fake,60);
  fake.viewerRequest++;resolve({items:[photo(60)]});
  assert.equal(await promise,false);assert.equal(opened,false);assert.equal(fake.viewerBusy,false);
});

test('keyboard navigation crosses pages and selects the nearest column',async()=>{
  context.window={innerHeight:900};let focused;
  const cell=(index,left)=>({index,left,width:100});
  const pages=[{layout:{rows:[{type:'photos',cells:[cell(58,0),cell(59,110)]}]}},{layout:{rows:[{type:'photos',cells:[cell(0,0),cell(1,110)]}]}}];
  const fake={total:62,focusRequest:0,generation:1,visible:true,get:async n=>pages[n],scrollToIndex(){},render(){},grid:{querySelector:s=>({focus:()=>focused=s})}};
  await LuzTimeline.prototype.navigateFocus.call(fake,59,'ArrowRight');assert.equal(fake.focusIndex,60);assert.match(focused,/60/);
  await LuzTimeline.prototype.navigateFocus.call(fake,59,'ArrowDown');assert.equal(fake.focusIndex,61);
  await LuzTimeline.prototype.navigateFocus.call(fake,60,'ArrowUp');assert.equal(fake.focusIndex,58);
  await LuzTimeline.prototype.navigateFocus.call(fake,61,'ArrowRight');assert.equal(fake.focusIndex,58);
});
test('late keyboard request cannot move focus after a route change',async()=>{
  let resolve,moved=false;context.window={innerHeight:900};
  const fake={total:120,focusRequest:0,generation:1,visible:true,get:()=>new Promise(done=>resolve=done),scrollToIndex:()=>moved=true,render(){}};
  const flight=LuzTimeline.prototype.navigateFocus.call(fake,59,'ArrowRight');fake.generation++;resolve({});await flight;assert.equal(moved,false);
});

test('removing the favorite anchor restores a neighboring photo instead of the first page',async()=>{
  const classes={add(){},remove(){}};
  context.AbortController=AbortController;context.URLSearchParams=URLSearchParams;
  context.document={body:{classList:classes}};context.window={scrollTo(){throw Error('must preserve position')}};
  const paths=[],restored=[];
  const fake={active:true,visible:true,generation:0,anchor:()=>({id:'removed',index:151,delta:100}),stop(){this.generation++},grid:{clientWidth:800,replaceChildren(){},classList:classes},
    api:async path=>{paths.push(path);return path.startsWith('timeline')?{items:[],revision:'new'}:{items:[],total:180,offset:path.includes('offset=120')?120:0,anchor_offset:null,revision:'new'}},
    put(){},onResult(){},scrollToIndex:(index,delta)=>restored.push([index,delta]),renderCalendar(){},schedule(){},onError(error){throw error}};
  await LuzTimeline.prototype.start.call(fake,{favorites:'1'},true);
  assert.deepEqual(restored,[[151,100]]);assert.equal(fake.focusIndex,151);assert.ok(paths.some(path=>path.includes('offset=120')&&path.includes('revision=new')));
});
