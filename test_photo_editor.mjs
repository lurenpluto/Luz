import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

function setup(metadataApi, locationApi=async()=>({state:'empty'})) {
  const api=(path,body)=>path.startsWith('photo-location/')?locationApi(path,body):metadataApi(path,body);
  class Node {
    constructor(){this.value='';this.hidden=false;this.disabled=false;this.textContent='';this.listeners={};this.children=[];this.classList={toggle(){}};}
    addEventListener(name,fn){this.listeners[name]=fn;}
    focus(){} removeAttribute(k){delete this[k];} setAttribute(k,v){this[k]=v;} append(...items){this.children.push(...items);} replaceChildren(...items){this.children=items;}
    showModal(){this.open=true;}
    close(){this.open=false;this.listeners.close?.();}
  }
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id);};
  const context=vm.createContext({module:{exports:{}},setTimeout,clearTimeout,document:{getElementById:get,createElement:()=>new Node()}});
  vm.runInContext(readFileSync(new URL('web/photo-editor.js',import.meta.url),'utf8'),context);
  const saved=[];
  const editor=new context.module.exports.LuzPhotoEditor({api,onSaved:(...args)=>saved.push(args)});
  editor.show({id:'one',name:'test.HEIC',original_id:'original'});
  return {editor,get,saved};
}
const data=(extra={})=>({revision:'r1',title:'标题',description:'说明',tags:['旅行','家人,朋友'],sidecar:'test.HEIC.xmp',exists:true,languages:{title:['fr-FR']},...extra});
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};};

test('load explains file, variant, sharing and preserved languages without mutation',async()=>{
  const calls=[],{editor,get}=setup(async(path,body)=>{calls.push({path,body});return data();});await editor.open();
  assert.equal(calls.length,1);assert.equal(calls[0].body,undefined);assert.match(get('photo-info-status').textContent,/fr-FR/);
  assert.match(get('photo-facts').children.map(n=>n.textContent).join(' '),/编辑版/);assert.match(get('photo-info-storage').textContent,/test.HEIC.xmp/);
});
test('saving sends only changed fields with revision and keeps comma tags intact',async()=>{
  const calls=[],{editor,get,saved}=setup(async(path,body)=>{calls.push({path,body});return data({revision:body?'r2':'r1'});});
  await editor.open();get('photo-info-title').value='新标题';await editor.save();
  assert.equal(calls[1].body.revision,'r1');assert.deepEqual(Object.keys(calls[1].body.changes),['title']);assert.equal(saved.length,1);
  assert.equal(get('photo-info-tags').value,'旅行\n家人,朋友');assert.equal(editor.data.revision,'r2');
});
test('tags split on lines deduplicate and explicit empty list clears tags',async()=>{
  let sent;const {editor,get}=setup(async(path,body)=>{sent=body;return data();});await editor.open();
  get('photo-info-tags').value='朋友,家人\n 新标签\n新标签';await editor.save();assert.equal(JSON.stringify(sent.changes.tags),'["朋友,家人","新标签"]');
  get('photo-info-tags').value='';await editor.save();assert.equal(JSON.stringify(sent.changes.tags),'[]');
});
test('unchanged data does not create a sidecar',async()=>{
  let mutations=0;const {editor,get}=setup(async(path,body)=>{if(body)mutations++;return data();});await editor.open();await editor.save();
  assert.equal(mutations,0);assert.match(get('photo-info-status').textContent,/没有需要/);
});
test('conflict retains draft and blocks overwrite until explicit reload',async()=>{
  const {editor,get,saved}=setup(async(path,body)=>{if(body)throw Object.assign(new Error('外部修改'),{status:409});return data();});
  await editor.open();get('photo-info-title').value='草稿';await editor.save();await editor.save();
  assert.equal(get('photo-info-title').value,'草稿');assert.equal(get('photo-info-save').disabled,true);assert.equal(get('photo-info-reload').hidden,false);assert.equal(saved.length,0);
  await editor.open(true);assert.equal(get('photo-info-title').value,'标题');assert.equal(get('photo-info-save').disabled,false);
});
test('read-only failure is visible, preserves draft and permits retry',async()=>{
  const {editor,get,saved}=setup(async(path,body)=>{if(body)throw Object.assign(new Error('只读磁盘'),{status:422});return data();});
  await editor.open();get('photo-info-description').value='my draft';await editor.save();
  assert.equal(get('photo-info-description').value,'my draft');assert.equal(get('photo-info-save').disabled,false);assert.equal(saved.length,0);assert.match(get('photo-info-error').textContent,/只读/);
});
test('late reads cannot populate another photo or a collapsed panel',async()=>{
  const a=deferred(),b=deferred();let count=0;
  const {editor,get}=setup(()=>++count===1?a.promise:b.promise);
  const first=editor.open(),second=editor.show({id:'two',name:'two.jpg'});
  b.resolve(data({title:'第二张'}));await second;a.resolve(data({title:'第一张'}));await first;
  assert.equal(get('photo-info-title').value,'第二张');
  editor.api=()=>a.promise;const opening=editor.open();editor.hide();await opening;
  assert.equal(editor.data,null);assert.equal(get('photo-details').hidden,true);
});
test('rapid save clicks mutate once and late save cannot change the next photo',async()=>{
  const pending=deferred();let mutations=0;
  const {editor,get,saved}=setup(async(path,body)=>{if(body){mutations++;return pending.promise;}return data({title:path.endsWith('two')?'第二张':'标题'});});
  await editor.open();get('photo-info-title').value='draft';const saving=editor.save();await editor.save();await editor.show({id:'two',name:'two.jpg'});
  pending.resolve(data({title:'saved',revision:'r2'}));await saving;
  assert.equal(mutations,1);assert.equal(saved.length,1);assert.equal(get('photo-info-title').value,'第二张');assert.equal(editor.expanded,true);
});
test('toggle and photo navigation retain separate unsaved drafts',async()=>{
  const {editor,get}=setup(async()=>data());await editor.open();get('photo-info-title').value='第一张草稿';editor.hide();await editor.open();
  assert.equal(get('photo-info-title').value,'第一张草稿');
  await editor.show({id:'two',name:'two.jpg'});get('photo-info-title').value='第二张草稿';await editor.show({id:'one',name:'one.jpg'});
  assert.equal(get('photo-info-title').value,'第一张草稿');
  await editor.show({id:'two',name:'two.jpg'});assert.equal(get('photo-info-title').value,'第二张草稿');
});
test('restored draft detects external revision and remains copyable',async()=>{
  let remote=data();const {editor,get}=setup(async()=>remote);await editor.open();get('photo-info-title').value='本地草稿';editor.hide();remote=data({revision:'r2',title:'外部'});await editor.open();
  assert.equal(get('photo-info-title').value,'本地草稿');assert.equal(get('photo-info-save').disabled,true);assert.equal(get('photo-info-fields').disabled,false);
  await editor.open(true);assert.equal(get('photo-info-title').value,'外部');assert.equal(editor.blocked,false);
});
test('save completing while panel is closed never resurrects old draft',async()=>{
  const pending=deferred();let remote=data();const {editor,get}=setup(async(path,body)=>body?pending.promise:remote);
  await editor.open();get('photo-info-title').value='已保存内容';const saving=editor.save();editor.hide();
  remote=data({title:'已保存内容',revision:'r2'});pending.resolve(remote);await saving;await editor.open();
  assert.equal(editor.data.revision,'r2');assert.equal(editor.drafts.size,0);assert.equal(editor.blocked,false);
});
test('reopen during pending save refreshes to the confirmed revision',async()=>{
  const pending=deferred();let remote=data();const {editor,get}=setup(async(path,body)=>body?pending.promise:remote);
  await editor.open();get('photo-info-title').value='保存内容';const saving=editor.save();editor.hide();await editor.open();
  assert.equal(get('photo-info-save').disabled,true);remote=data({title:'保存内容',revision:'r2'});pending.resolve(remote);await saving;await new Promise(resolve=>setImmediate(resolve));
  assert.equal(editor.data.revision,'r2');assert.equal(get('photo-info-title').value,'保存内容');assert.equal(editor.blocked,false);
});
test('unsupported sidecar disables editor and provides reload',async()=>{
  const {editor,get}=setup(async()=>{throw new Error('格式不支持');});await editor.open();
  assert.equal(get('photo-info-fields').disabled,true);assert.equal(get('photo-info-save').disabled,true);assert.equal(get('photo-info-reload').hidden,false);
});

test('location renders zero coordinates and builds an explicit map link',async()=>{
  const {editor,get}=setup(async()=>data(),async()=>({state:'ready',latitude:0,longitude:0}));await editor.open();
  assert.equal(get('location-map').hidden,false);assert.match(get('location-map').href,/mlat=0.000000&mlon=0.000000/);assert.equal(get('location-privacy').hidden,false);
  editor.hide();
});
test('late location cannot leak previous coordinates into another photo',async()=>{
  const pending=deferred();let count=0;
  const {editor,get}=setup(async()=>data(),()=>++count===1?pending.promise:Promise.resolve({state:'empty'}));
  await editor.open();await editor.show({id:'two',name:'two.jpg'});pending.resolve({state:'ready',latitude:22,longitude:114});await new Promise(resolve=>setImmediate(resolve));
  assert.equal(get('location-map').hidden,true);assert.equal(get('location-map').href,undefined);assert.match(get('location-status').textContent,/未读取到/);
});
test('location failure does not disable text editing and exposes retry',async()=>{
  const {editor,get}=setup(async()=>data(),async()=>{throw new Error('目录不可用');});await editor.open();
  assert.equal(get('photo-info-save').disabled,false);assert.equal(get('location-retry').hidden,false);assert.equal(get('location-map').hidden,true);
});
test('invalid coordinates never become external map links',async()=>{
  for(const latitude of [NaN,Infinity,91,'22.5']){
    const {editor,get}=setup(async()=>data(),async()=>({state:'ready',latitude,longitude:114}));await editor.open();
    assert.equal(get('location-map').hidden,true);assert.equal(get('location-retry').hidden,false);
  }
});
test('closing details cancels pending location polling',async()=>{
  const {editor,get}=setup(async()=>data(),async()=>({state:'pending'}));await editor.open();
  assert.ok(editor.locationTimer);editor.hide();assert.equal(editor.locationTimer._destroyed,true);assert.equal(get('location-map').hidden,true);
});
