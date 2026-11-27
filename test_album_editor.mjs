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
  const context=vm.createContext({module:{exports:{}},URLSearchParams,setTimeout,clearTimeout,document:{body:{classList:{add(){},remove(){}}},getElementById:get,createElement:()=>new Node()}});
  vm.runInContext(readFileSync(new URL('web/album-editor.js',import.meta.url),'utf8'),context);
  const saved=[],errors=[];
  const editor=new context.module.exports.LuzAlbumEditor({api,onSaved:(...args)=>saved.push(args),onHeading(){},onError:error=>errors.push(error)});
  editor.scope={source:'one',path:'trip'};editor.key=editor.scopeKey(editor.scope);
  return {editor,get,saved,errors};
}
const data=(extra={})=>({revision:'r1',title:'标题',description:'说明',album_id:'album',cover:{asset_id:'asset'},cover_photo_id:'photo',metadata_error:'',...extra});
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};};

test('saving text preserves existing cover unless explicitly changed',async()=>{
  const calls=[],{editor,get,saved}=setup(async(path,body)=>{calls.push({path,body});return data();});
  await editor.open();get('album-edit-name').value='新标题';await editor.save();
  assert.equal(calls[1].body.revision,'r1');assert.equal(calls[1].body.changes.title,'新标题');
  assert.equal(Object.hasOwn(calls[1].body.changes,'cover_photo_id'),false);
  assert.equal(saved.length,1);assert.equal(get('album-details').hidden,false);
});
test('automatic cover is explicit null and does not remove other fields',async()=>{
  let payload;const {editor,get}=setup(async(path,body)=>{if(body)payload=body;return data();});
  await editor.open();get('album-cover-auto').onclick();await editor.save();
  assert.equal(payload.changes.cover_photo_id,null);assert.deepEqual(Object.keys(payload.changes),['cover_photo_id']);
});
test('conflict retains draft and disables overwrite until reload',async()=>{
  const {editor,get,saved}=setup(async(path,body)=>{if(body)throw Object.assign(new Error('已被修改'),{status:409});return data();});
  await editor.open();get('album-edit-name').value='我的草稿';await editor.save();
  assert.equal(saved.length,0);assert.equal(get('album-details').hidden,false);assert.equal(get('album-edit-name').value,'我的草稿');
  assert.equal(get('album-edit-save').disabled,true);assert.equal(get('album-edit-reload').hidden,false);
});
test('failed persistence never signals success and can retry',async()=>{
  const {editor,get,saved}=setup(async(path,body)=>{if(body)throw new Error('只读磁盘');return data();});
  await editor.open();get('album-edit-description').value='待保存说明';await editor.save();assert.equal(saved.length,0);assert.equal(get('album-edit-save').disabled,false);assert.match(get('album-edit-error').textContent,/只读/);
});
test('rapid save clicks share one mutation and late save cannot close another dialog',async()=>{
  const pending=deferred();let mutations=0;
  const {editor,get,saved}=setup(async(path,body)=>{if(body){mutations++;return pending.promise;}return data();});
  await editor.open();get('album-edit-name').value='保存标题';const first=editor.save();await editor.save();editor.hide();
  pending.resolve(data());await first;assert.equal(mutations,1);assert.equal(saved.length,1);
});
test('late summary response cannot replace a different album',async()=>{
  const a=deferred(),b=deferred();let count=0;const {editor,get}=setup(()=>++count===1?a.promise:b.promise);
  const first=editor.context({source:'one',path:'first',photos:'all'});const second=editor.context({source:'one',path:'second',photos:'all'});
  b.resolve(data({description:'第二本'}));await second;a.resolve(data({description:'第一本'}));await first;
  assert.equal(editor.data.description,'第二本');
});
test('corrupt manifest prevents editing and closing ignores late load',async()=>{
  const {editor,get}=setup(async()=>data({metadata_error:'格式不支持'}));await editor.open();
  assert.equal(get('album-edit-fields').disabled,true);assert.equal(get('album-edit-save').disabled,true);
  const pending=deferred();editor.api=()=>pending.promise;const opening=editor.open();editor.hide();pending.resolve(data());await opening;
  assert.equal(get('album-edit-fields').disabled,true);
});
test('cover picker scopes search and pins pagination revision',async()=>{
  const calls=[],{editor,get}=setup(async path=>{calls.push(path);return {items:[{id:'selected',name:'一张.jpg'}],total:65,offset:0,next:60,revision:'p1'};});
  editor.editScope={source:'one',path:'trip'};get('album-cover-search').value='IMG';await editor.loadCandidates(0);await editor.loadCandidates(60);
  const params=new URLSearchParams(calls[1].split('?')[1]);assert.equal(params.get('source'),'one');assert.equal(params.get('album'),'trip');assert.equal(params.get('q'),'IMG');assert.equal(params.get('revision'),'p1');
  get('album-cover-grid').children[0].onclick();assert.equal(editor.coverId,'selected');assert.equal(editor.coverDirty,true);
});

test('album drafts survive toggling and moving between folders',async()=>{
  const {editor,get}=setup(async()=>data());await editor.open();get('album-edit-description').value='第一本草稿';editor.hide();await editor.open();
  assert.equal(get('album-edit-description').value,'第一本草稿');
  await editor.context({source:'one',path:'other'});await editor.open();get('album-edit-description').value='第二本草稿';
  await editor.context({source:'one',path:'trip'});await editor.open();assert.equal(get('album-edit-description').value,'第一本草稿');
});
test('quick cover only writes the selected photo and advances an open text draft',async()=>{
  let remote=data();const calls=[];const {editor,get}=setup(async(path,body)=>{calls.push({path,body});if(body)remote={...remote,...body.changes,revision:'r'+calls.length};return remote;});
  await editor.open();get('album-edit-description').value='未保存说明';editor.showPhoto({id:'new-cover',source_id:'one',folder:'trip/day'});await editor.setCover();
  const cover=calls.find(c=>c.body);assert.deepEqual(Object.keys(cover.body.changes),['cover_photo_id']);assert.equal(cover.body.path,'trip');assert.equal(cover.body.changes.cover_photo_id,'new-cover');
  assert.equal(get('album-edit-description').value,'未保存说明');const revision=remote.revision;editor.hide();await editor.open();assert.equal(editor.blocked,false);
  await editor.save();assert.equal(calls.at(-1).body.revision,revision);assert.deepEqual(Object.keys(calls.at(-1).body.changes),['description']);
});
test('quick cover has no action outside the current album and retains scope during navigation',async()=>{
  const pending=deferred(),calls=[];const {editor,get,saved}=setup(async(path,body)=>{calls.push({path,body});return body?pending.promise:data();});
  editor.showPhoto({id:'wrong',source_id:'other',folder:'trip'});assert.equal(get('set-album-cover').hidden,true);await editor.setCover();assert.equal(calls.length,0);
  editor.showPhoto({id:'right',source_id:'one',folder:'trip/day'});const saving=editor.setCover();await new Promise(resolve=>setImmediate(resolve));
  await editor.context({source:'one',path:'other'});editor.showPhoto({id:'other',source_id:'one',folder:'other'});
  pending.resolve(data({title:'保存的旧相册',cover_photo_id:'right',revision:'r2'}));await saving;
  assert.equal(saved[0][0].path,'trip');assert.equal(editor.data.title,'标题');assert.equal(get('cover-message').textContent,'');
});
test('quick cover conflict reports failure without changing selection',async()=>{
  const {editor,get,saved}=setup(async(path,body)=>{if(body)throw Object.assign(new Error('相册被修改'),{status:409});return data();});
  editor.data=data();editor.showPhoto({id:'new',source_id:'one',folder:'trip'});await editor.setCover();
  assert.equal(saved.length,0);assert.equal(editor.data.cover_photo_id,'photo');assert.match(get('cover-message').textContent,/被修改/);assert.equal(get('set-album-cover').disabled,false);
});
test('closed pending album save cannot restore stale revision on reopening',async()=>{
  const pending=deferred();let remote=data();const {editor,get}=setup(async(path,body)=>body?pending.promise:remote);
  await editor.open();get('album-edit-name').value='保存标题';const saving=editor.save();editor.hide();remote=data({title:'保存标题',revision:'r2'});pending.resolve(remote);await saving;await editor.open();
  assert.equal(editor.editData.revision,'r2');assert.equal(editor.blocked,false);assert.equal(editor.drafts.size,0);
});
test('album external revision leaves restored draft editable but prevents overwrite',async()=>{
  let remote=data();const {editor,get}=setup(async()=>remote);await editor.open();get('album-edit-name').value='草稿';editor.hide();remote=data({title:'外部',revision:'r2'});await editor.open();
  assert.equal(get('album-edit-name').value,'草稿');assert.equal(get('album-edit-save').disabled,true);assert.equal(get('album-edit-fields').disabled,false);
  await editor.open(true);assert.equal(get('album-edit-name').value,'外部');assert.equal(editor.blocked,false);
});
