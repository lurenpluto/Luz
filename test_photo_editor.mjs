import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

function setup(api) {
  class Node {
    constructor(){this.value='';this.hidden=false;this.disabled=false;this.textContent='';this.listeners={};}
    addEventListener(name,fn){this.listeners[name]=fn;}
    focus(){}
    showModal(){this.open=true;}
    close(){this.open=false;this.listeners.close?.();}
  }
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id);};
  const context=vm.createContext({module:{exports:{}},document:{getElementById:get}});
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
  assert.match(get('photo-info-filename').textContent,/当前编辑版/);assert.match(get('photo-info-storage').textContent,/test.HEIC.xmp/);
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
  await editor.open();assert.equal(get('photo-info-title').value,'标题');assert.equal(get('photo-info-save').disabled,false);
});
test('read-only failure is visible, preserves draft and permits retry',async()=>{
  const {editor,get,saved}=setup(async(path,body)=>{if(body)throw Object.assign(new Error('只读磁盘'),{status:422});return data();});
  await editor.open();get('photo-info-description').value='my draft';await editor.save();
  assert.equal(get('photo-info-description').value,'my draft');assert.equal(get('photo-info-save').disabled,false);assert.equal(saved.length,0);assert.match(get('photo-info-error').textContent,/只读/);
});
test('late read never populates another photo or a closed dialog',async()=>{
  const pending=deferred();const {editor,get}=setup(()=>pending.promise);const opening=editor.open();editor.show({id:'two',name:'two.jpg'});
  pending.resolve(data());await opening;assert.equal(editor.data,null);assert.equal(get('photo-info-dialog').open,false);
});
test('rapid save clicks mutate once and late save cannot change next photo',async()=>{
  const pending=deferred();let mutations=0;const {editor,get,saved}=setup(async(path,body)=>{if(body){mutations++;return pending.promise;}return data();});
  await editor.open();get('photo-info-title').value='draft';const save=editor.save();await editor.save();editor.show({id:'two',name:'two.jpg'});
  pending.resolve(data({title:'saved'}));await save;assert.equal(mutations,1);assert.equal(saved.length,1);assert.equal(editor.item.id,'two');assert.equal(get('photo-info-dialog').open,false);
});
test('unsupported sidecar disables editor and provides reload',async()=>{
  const {editor,get}=setup(async()=>{throw new Error('格式不支持');});await editor.open();
  assert.equal(get('photo-info-fields').disabled,true);assert.equal(get('photo-info-save').disabled,true);assert.equal(get('photo-info-reload').hidden,false);
});
