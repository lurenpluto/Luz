import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

function setup(api = async () => result()) {
  class Node {
    constructor() { this.children = []; this.dataset = {}; this.textContent = ''; this.classList = {add() {}, remove() {}}; }
    setAttribute(key, value) { this[key] = value; }
    removeAttribute(key) { delete this[key]; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; this.textContent = ''; }
    querySelector() { return null; }
  }
  const nodes = new Map(), get = id => { if (!nodes.has(id)) nodes.set(id, new Node()); return nodes.get(id); };
  const window = {scrollY:0, scrollTo({top}) { this.scrollY = top; }};
  const location = {hash:'#albums'}, errors = [], opened = [];
  const context = vm.createContext({module:{exports:{}}, URLSearchParams, AbortController, setTimeout, clearTimeout, window, location,
    document:{getElementById:get, createElement:() => new Node(), createTextNode:text => ({textContent:text}), body:new Node()}});
  vm.runInContext(readFileSync(new URL('web/albums.js', import.meta.url), 'utf8'), context);
  const {AlbumRoutes, LuzAlbums} = context.module.exports;
  const albums = new LuzAlbums({api, observe() {}, clearImages() {}, onOpen:(...args) => opened.push(args), onError:error => errors.push(error)});
  return {albums, routes:AlbumRoutes, window, location, get, errors, opened};
}
const result = (extra = {}) => ({items:[],total:0,next:null,offset:0,revision:'1',partial:false,parent:null,breadcrumbs:[],photo_count:0,...extra});
const text = node => [node.textContent, ...(node.children || []).map(text)].join(' ');
const deferred = () => { let resolve; const promise = new Promise(done => resolve = done); return {promise,resolve}; };

test('album links round trip Unicode, reserved characters, direct root and folder mode', () => {
  const {routes} = setup();
  for (const path of ['', '我的照片2025/旅行 & 100% #1']) {
    const route = {source:'a',path,mode:'years',query:'上海 & 苏州',photos:'direct',offset:60};
    assert.deepEqual(JSON.parse(JSON.stringify(routes.parse(routes.url(route)))), route);
  }
  assert.equal(routes.parse('#settings'),null);
  assert.equal(routes.parse('#albums').path,null);
  assert.equal(routes.parse('#albums?offset=3.5').offset,3);
  assert.equal(routes.parse('#albums?offset=-5').offset,0);
  assert.equal(routes.card({}, {source_id:'a',path:'',kind:'album',direct:true}).photos,'direct');
  assert.equal(routes.card({}, {source_id:'a',path:'trip',kind:'collection'}).photos,'');
});

test('source switch cancels old work and never paints a late album response', async () => {
  const first = deferred(), second = deferred(), calls = [];
  const {albums, routes, get} = setup((url, body, signal) => { calls.push({url,signal}); return calls.length === 1 ? first.promise : second.promise; });
  const old = albums.load(routes.parse('#albums?source=a'));
  const current = albums.load(routes.parse('#albums?source=b'));
  second.resolve(result({total:2})); await current;
  first.resolve(result({total:99})); await old;
  assert.ok(calls[0].signal.aborted);
  assert.equal(albums.result.total,2);
  assert.match(get('album-summary').textContent,/2 个/);
});

test('return from photo view restores album scroll without overwriting it', async () => {
  const {albums, routes, window} = setup();
  const route = routes.parse('#albums');
  await albums.load(route); window.scrollY = 700; albums.leave();
  window.scrollY = 1500; await albums.load(route);
  assert.equal(window.scrollY,700);
});

test('pagination pins revision and refreshing a later page changes route once', async () => {
  const calls = [], {albums, routes, location} = setup(async url => { calls.push(url); return result({total:125,next:60}); });
  await albums.load(routes.parse('#albums'));
  location.hash = '#albums?offset=60'; await albums.load(routes.parse(location.hash));
  assert.equal(new URLSearchParams(calls[1].split('?')[1]).get('revision'),'1');
  albums.reload();
  assert.equal(location.hash,'#albums'); assert.equal(calls.length,2);
  await albums.load(routes.parse(location.hash));
  assert.equal(new URLSearchParams(calls[2].split('?')[1]).has('revision'),false);
});

test('empty collection search is visible even when the parent contains direct photos', async () => {
  const {albums, routes, get} = setup(async () => result({parent:{name:'旅行',kind:'collection',photo_count:4,direct_count:2}}));
  await albums.load(routes.parse('#albums?source=a&path=trip&q=missing'));
  assert.equal(get('album-message').hidden,false);
  assert.match(text(get('album-message')),/没有找到这个相册/);
  assert.equal(get('album-direct').hidden,true);
});

test('failed new scope clears old cards and offers login without claiming empty library', async () => {
  let fail = false;
  const error = Object.assign(new Error('请登录'),{login:'/login'});
  const {albums, routes, get, errors} = setup(async () => { if (fail) throw error; return result(); });
  await albums.load(routes.parse('#albums'));
  get('album-grid').append({textContent:'old'}); fail = true;
  await albums.load(routes.parse('#albums?source=b'));
  assert.equal(get('album-grid').children.length,0);
  assert.equal(albums.result,null);
  assert.equal(errors[0],error);
  assert.match(text(get('album-message')),/请登录/);
  assert.doesNotMatch(text(get('album-message')),/还没有收录/);
});

test('closing direct-photo viewer ignores a late next-page response', async () => {
  const pending = deferred(), {albums, routes, opened, window} = setup(() => pending.promise);
  albums.route = routes.parse('#albums?source=a&path=trip');
  const page = {items:Array.from({length:60},(_,i)=>({id:String(i)})),offset:0,total:61,revision:'1'};
  window.scrollY = 360; albums.openViewer(page,59); const request = albums.step(1);
  albums.closeViewer(); pending.resolve({items:[{id:'60'}],offset:60,total:61,revision:'1'}); await request;
  assert.equal(albums.viewer,null); assert.equal(opened.length,1); assert.equal(window.scrollY,360);
});

test('direct-photo request keeps source, exact folder and empty root in its filter', async () => {
  const calls = [], {albums, routes} = setup(async url => {
    calls.push(url);
    return url.startsWith('albums?') ? result({parent:{name:'来源',kind:'collection',photo_count:8,direct_count:2}}) : {items:[],total:2};
  });
  await albums.load(routes.parse('#albums?source=a&path='));
  const params = new URLSearchParams(calls[1].split('?')[1]);
  assert.equal(params.get('source'),'a'); assert.equal(params.get('album'),''); assert.equal(params.get('direct'),'1');
});
