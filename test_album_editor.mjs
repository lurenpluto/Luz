import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

function setup(api) {
  class Node {
    constructor(){this.value='';this.children=[];this.dataset={};this.listeners={};this.hidden=false;this.disabled=false;this.textContent='';}
    addEventListener(name,fn){this.listeners[name]=fn;}
    reset(){} focus(){} setAttribute(k,v){this[k]=v;} removeAttribute(k){delete this[k];}
    append(...items){this.children.push(...items);} replaceChildren(...items){this.children=items;}
    querySelectorAll(){return this.children;} showModal(){this.open=true;}
    close(){this.open=false;this.listeners.close?.();}
  }
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id);};
  const context=vm.createContext({module:{exports:{}},URLSearchParams,setTimeout,clearTimeout,document:{getElementById:get,createElement:()=>new Node()}});
  vm.runInContext(readFileSync(new URL('web/album-editor.js',import.meta.url),'utf8'),context);
  const saved=[],errors=[];
  const editor=new context.module.exports.LuzAlbumEditor({api,onSaved:(...args)=>saved.push(args),onHeading(){},onError:error=>errors.push(error)});
  editor.scope={source:'one',path:'trip'};
  return {editor,get,saved,errors};
}
const data=(extra={})=>({revision:'r1',title:'标题',description:'说明',album_id:'album',cover:{asset_id:'asset'},cover_photo_id:'photo',metadata_error:'',...extra});
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};};

test('saving text preserves existing cover unless explicitly changed',async()=>{
  const calls=[],{editor,get,saved}=setup(async(path,body)=>{calls.push({path,body});return data();});
  await editor.open();get('album-edit-name').value='新标题';await editor.save();
  assert.equal(calls[1].body.revision,'r1');assert.equal(calls[1].body.changes.title,'新标题');
  assert.equal(Object.hasOwn(calls[1].body.changes,'cover_photo_id'),false);
  assert.equal(saved.length,1);assert.equal(get('album-edit-dialog').open,false);
});
test('automatic cover is explicit null and does not remove other fields',async()=>{
  let payload;const {editor,get}=setup(async(path,body)=>{if(body)payload=body;return data();});
  await editor.open();get('album-cover-auto').onclick();await editor.save();
  assert.equal(payload.changes.cover_photo_id,null);assert.equal(payload.changes.description,'说明');
});
test('conflict retains draft and disables overwrite until reload',async()=>{
  const {editor,get,saved}=setup(async(path,body)=>{if(body)throw Object.assign(new Error('已被修改'),{status:409});return data();});
  await editor.open();get('album-edit-name').value='我的草稿';await editor.save();
  assert.equal(saved.length,0);assert.equal(get('album-edit-dialog').open,true);assert.equal(get('album-edit-name').value,'我的草稿');
  assert.equal(get('album-edit-save').disabled,true);assert.equal(get('album-edit-reload').hidden,false);
});
test('failed persistence never signals success and can retry',async()=>{
  const {editor,get,saved}=setup(async(path,body)=>{if(body)throw new Error('只读磁盘');return data();});
  await editor.open();await editor.save();assert.equal(saved.length,0);assert.equal(get('album-edit-save').disabled,false);assert.match(get('album-edit-error').textContent,/只读/);
});
test('rapid save clicks share one mutation and late save cannot close another dialog',async()=>{
  const pending=deferred();let mutations=0;
  const {editor,get,saved}=setup(async(path,body)=>{if(body){mutations++;return pending.promise;}return data();});
  await editor.open();const first=editor.save();await editor.save();get('album-edit-dialog').close();
  pending.resolve(data());await first;assert.equal(mutations,1);assert.equal(saved.length,1);
});
test('late summary response cannot replace a different album',async()=>{
  const a=deferred(),b=deferred();let count=0;const {editor,get}=setup(()=>++count===1?a.promise:b.promise);
  const first=editor.context({source:'one',path:'first',photos:'all'});const second=editor.context({source:'one',path:'second',photos:'all'});
  b.resolve(data({description:'第二本'}));await second;a.resolve(data({description:'第一本'}));await first;
  assert.equal(get('photo-album-description').textContent,'第二本');assert.equal(editor.data.description,'第二本');
});
test('corrupt manifest prevents editing and closing ignores late load',async()=>{
  const {editor,get}=setup(async()=>data({metadata_error:'格式不支持'}));await editor.open();
  assert.equal(get('album-edit-fields').disabled,true);assert.equal(get('album-edit-save').disabled,true);
  const pending=deferred();editor.api=()=>pending.promise;const opening=editor.open();get('album-edit-dialog').close();pending.resolve(data());await opening;
  assert.equal(get('album-edit-fields').disabled,true);
});
test('cover picker scopes search and pins pagination revision',async()=>{
  const calls=[],{editor,get}=setup(async path=>{calls.push(path);return {items:[{id:'selected',name:'一张.jpg'}],total:65,offset:0,next:60,revision:'p1'};});
  editor.editScope={source:'one',path:'trip'};get('album-cover-search').value='IMG';await editor.loadCandidates(0);await editor.loadCandidates(60);
  const params=new URLSearchParams(calls[1].split('?')[1]);assert.equal(params.get('source'),'one');assert.equal(params.get('album'),'trip');assert.equal(params.get('q'),'IMG');assert.equal(params.get('revision'),'p1');
  get('album-cover-grid').children[0].onclick();assert.equal(editor.coverId,'selected');assert.equal(editor.coverDirty,true);
});
