import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
function setup(api) {
  class Node {
    constructor(){this.value='';this.checked=false;this.hidden=false;this.textContent='';this.children=[];}
    setAttribute(k,v){this[k]=v;} append(...items){this.children.push(...items);} replaceChildren(...items){this.children=items;}
  }
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id);};
  const context=vm.createContext({module:{exports:{}},URL,AbortController,document:{getElementById:get,createElement:()=>new Node()}});
  vm.runInContext(readFileSync(new URL('web/maps.js',import.meta.url),'utf8'),context);
  return {maps:new context.module.exports.LuzMaps({api}),get};
}
const result={state:'ready',provider:'google',label:'美国 · 旧金山',attribution:'Google Maps',link:'https://www.google.com/maps/search/?api=1&query=37,-122',map_url:'/photo-album/api/photo-map/one?ticket=token'};
test('constructor and settings do not query photos or create a map',async()=>{
  const calls=[],{maps,get}=setup(async(path)=>{calls.push(path);return {provider:'google',enabled:false,show_map:true,key_configured:true,revision:'r1'};});
  assert.equal(calls.length,0);await maps.loadSettings();assert.deepEqual(calls,['map-settings']);assert.equal(get('maps-key').value,'');assert.equal(get('place-card').children.length,0);
});
test('opening a detail shows same-provider city attribution and local map only',async()=>{
  const calls=[],{maps,get}=setup(async(path)=>{calls.push(path);return result;});await maps.open({id:'one'});
  assert.deepEqual(calls,['photo-place/one']);assert.equal(get('place-label').textContent,result.label);
  assert.equal(get('place-attribution').textContent,'Google Maps');assert.equal(get('place-card').children[0].children[0].src,result.map_url);
});
test('close aborts and late responses cannot restore a map',async()=>{
  let resolve,signal;const {maps,get}=setup((path,body,s)=>{signal=s;return new Promise(r=>resolve=r);});
  const pending=maps.open({id:'one'});maps.close();resolve(result);await pending;
  assert.equal(signal.aborted,true);assert.equal(get('place-section').hidden,true);assert.equal(get('place-card').children.length,0);
});
test('switching photos ignores previous city and map',async()=>{
  let resolve;const {maps,get}=setup(path=>path.endsWith('one')?new Promise(r=>resolve=r):Promise.resolve({state:'disabled'}));
  const first=maps.open({id:'one'});await maps.open({id:'two'});resolve(result);await first;
  assert.equal(get('place-label').textContent,'');assert.equal(get('place-settings').hidden,false);assert.equal(get('place-card').children.length,0);
});
test('provider error and image failure provide manual retry without loops',async()=>{
  let count=0;const {maps,get}=setup(async()=>{count++;return {...result,state:'error',error:'额度不足'};});await maps.open({id:'one'});
  assert.equal(get('place-status').textContent,'额度不足');assert.equal(get('place-retry').hidden,false);
  get('place-card').children[0].children[0].onerror();assert.match(get('place-status').textContent,/地图加载失败/);assert.equal(count,1);
});
test('settings preserve an existing key, clear it deliberately, and never query a photo',async()=>{
  const calls=[],config={provider:'google',enabled:true,show_map:true,key_configured:true,revision:'r1'};
  const {maps,get}=setup(async(path,body)=>{calls.push({path,body});return config;});await maps.loadSettings();await maps.save();
  assert.equal(calls[1].body.key,null);get('maps-clear').checked=true;await maps.save();assert.equal(calls[2].body.key,'');assert.equal(calls[2].body.enabled,false);
  assert.ok(calls.every(c=>c.path==='map-settings'));
});
