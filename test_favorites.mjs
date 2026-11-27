import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
const pending=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return{promise,resolve,reject}};
function setup(api){
  const node=()=>({children:[],textContent:'',setAttribute(name,value){this[name]=value},append(child){this.children.push(child)}});
  const context=vm.createContext({module:{exports:{}},document:{createElement:node}});
  vm.runInContext(readFileSync(new URL('web/favorites.js',import.meta.url),'utf8'),context);
  const button=node(),message=node(),changes=[];
  const control=new context.module.exports.LuzFavorites({api,button,message,onChange:r=>changes.push(r),onError(){}});
  return{control,button,message,changes};
}
test('favorite waits for persistence and suppresses double clicks',async()=>{
  const save=pending(),calls=[];
  const {control,button,changes}=setup(async(url,body)=>{calls.push(body);return body?save.promise:{favorite:false}});
  const photo={id:'one',favorite:false};await control.show(photo);
  const first=control.toggle();await control.toggle();assert.equal(button.disabled,true);assert.equal(photo.favorite,false);
  save.resolve({id:'one',favorite:true});await first;
  assert.equal(changes.length,1);assert.equal(calls.length,2);assert.equal(photo.favorite,true);assert.equal(button['aria-pressed'],'true');
});
test('failed write preserves the previous favorite state and remains retryable',async()=>{
  const {control,message,button}=setup(async(url,body)=>{if(body)throw new Error('offline');return{favorite:true}});
  const photo={id:'one'};await control.show(photo);await control.toggle();
  assert.equal(photo.favorite,true);assert.equal(button.disabled,false);assert.match(message.textContent,/未保存/);
});
test('late read cannot replace the favorite state of a different photo',async()=>{
  const first=pending();const {control,button}=setup(url=>url.endsWith('one')?first.promise:Promise.resolve({favorite:false}));
  const old=control.show({id:'one'});await control.show({id:'two'});first.resolve({favorite:true});await old;
  assert.equal(control.item.id,'two');assert.equal(button['aria-pressed'],'false');
});
test('closing during a save still records its result without reopening the viewer',async()=>{
  const save=pending(),{control,changes,button}=setup(async(url,body)=>body?save.promise:{favorite:false});
  await control.show({id:'one'});const flight=control.toggle();control.close();save.resolve({id:'one',favorite:true});await flight;
  assert.equal(control.item,null);assert.equal(changes.length,1);assert.equal(button.disabled,true);
});
test('failed state read disables toggling until explicit retry succeeds',async()=>{
  let fail=true;const {control,button,message}=setup(async()=>{if(fail)throw new Error('offline');return{favorite:true}});
  await control.show({id:'one'});assert.equal(button.disabled,true);assert.equal(message.children.length,1);
  fail=false;await message.children[0].onclick();assert.equal(button.disabled,false);assert.equal(button['aria-pressed'],'true');
});

test('reopening the same photo during a save updates the new photo object',async()=>{
  const save=pending(),{control,button}=setup(async(url,body)=>body?save.promise:{favorite:false});
  await control.show({id:'one'});const flight=control.toggle();control.close();
  const reopened={id:'one',favorite:false};await control.show(reopened);
  assert.equal(button.disabled,true);save.resolve({id:'one',favorite:true});await flight;
  assert.equal(reopened.favorite,true);assert.equal(button.disabled,false);assert.equal(button['aria-pressed'],'true');
});

test('portable revision is sent and conflicts require an explicit reload',async()=>{
  let payload;
  const {control,button,message,changes}=setup(async(url,body)=>{if(body){payload=body;throw Object.assign(new Error('external change'),{status:409});}return {favorite:true,revision:'external-r1'};});
  await control.show({id:'one'});await control.toggle();
  assert.equal(payload.revision,'external-r1');assert.equal(payload.favorite,false);
  assert.equal(button.disabled,true);assert.equal(changes.length,0);
  assert.equal(message.children[0].textContent,'重新读取收藏');
  await message.children[0].onclick();assert.equal(button.disabled,false);
});
