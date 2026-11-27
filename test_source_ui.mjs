import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('web/app.js', import.meta.url), 'utf8').split("\n$('all').onclick")[0];
function app() {
  class Node {
    constructor(tag = '') { this.tagName = tag; this.children = []; this.dataset = {}; this.hidden = false; this.textContent = ''; this.classList = {toggle() {}}; }
    setAttribute(name, value) { this[name] = value; }
    removeAttribute(name) { delete this[name]; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; this.textContent = ''; }
  }
  const nodes = new Map();
  const get = id => { if (!nodes.has(id)) nodes.set(id, new Node()); return nodes.get(id); };
  const context = vm.createContext({
    IntersectionObserver: class {disconnect() {} observe() {}},
    document: {getElementById: get, createElement: tag => new Node(tag), createTextNode: text => ({textContent: text})},
    location: {origin: 'http://localhost', href: 'http://localhost/photo-album/'}, URL, URLSearchParams,
  });
  vm.runInContext(source, context);
  return {context, get, run: code => vm.runInContext(code, context)};
}
const item = (state = 'ready', extra = {}) => ({id: 'one', name: '照片', state, total: 0, scanned: 0, recursive: true, ...extra});
const allText = node => [node.textContent, ...(node.children || []).map(allText)].join(' ');

test('first use offers adding a source, while a completed empty scan offers source management', () => {
  const {context} = app();
  assert.equal(context.galleryEmptyState([], '', '', '').action, 'add');
  const empty = context.galleryEmptyState([item()], 'one', '', '');
  assert.equal(empty.kind, 'empty');
  assert.equal(empty.action, 'manage');
  assert.match(empty.text, /扫描已完成/);
});

test('queued and scanning sources never claim the directory has no photos', () => {
  const {context} = app();
  const queued = context.galleryEmptyState([item('queued')], '', '', '');
  assert.equal(queued.kind, 'scanning');
  assert.match(queued.title, /等待扫描/);
  const scanning = context.galleryEmptyState([item('scanning', {scanned: 250})], '', '', '');
  assert.match(scanning.text, /250/);
  assert.equal(scanning.action, 'manage');
});

test('empty search keeps a clear-search action even when indexing continues', () => {
  const {context} = app();
  const empty = context.galleryEmptyState([item('scanning')], 'one', '夏天', '');
  assert.equal(empty.action, 'clear');
  assert.match(empty.text, /扫描还在继续/);
});

test('offline selected source can retry; aggregate empty view leads to source management', () => {
  const {context} = app();
  assert.equal(context.galleryEmptyState([item('offline')], 'one', '', '').action, 'scan');
  assert.equal(context.galleryEmptyState([item(), item('offline', {id: 'two'})], '', '', '').action, 'manage');
  assert.equal(context.galleryEmptyState([item('error')], 'one', '', '').kind, 'offline');
});

test('folder scope and nonrecursive source explain their different empty results', () => {
  const {context} = app();
  assert.equal(context.galleryEmptyState([item()], 'one', '', '旅行').action, 'root');
  assert.match(context.galleryEmptyState([item('ready', {recursive: false})], 'one', '', '').text, /不包含子文件夹/);
});

test('initial connection is loading, not an empty-library prompt', () => {
  const {run, get} = app();
  run('renderGalleryState()');
  assert.equal(get('message').dataset.kind, 'loading');
  assert.doesNotMatch(allText(get('message')), /添加/);
  assert.equal(get('gallery-toolbar').hidden, true);
});

test('failed connection cannot offer adding a source, even before the first status response', () => {
  const {run, get} = app();
  run("state.connectionError = new Error('连接失败'); renderGalleryState()");
  assert.equal(get('message').dataset.kind, 'error');
  assert.match(allText(get('message')), /重新连接/);
  assert.doesNotMatch(allText(get('message')), /添加/);
});

test('successful empty-library response exposes onboarding and hides pagination', () => {
  const {run, get} = app();
  run('state.ready = true; state.connected = true; renderGalleryState()');
  assert.equal(get('message').dataset.kind, 'welcome');
  assert.match(allText(get('message')), /添加第一个照片来源/);
  assert.equal(get('pagination').hidden, true);
});

test('all-sources view surfaces offline sources and retains ongoing scan information', () => {
  const {run, get} = app();
  run("state.connected = true; state.sources = " + JSON.stringify([item('offline'), item('scanning', {id: 'two', scanned: 12})]) + "; renderSourceNotice()");
  assert.equal(get('source-notice').hidden, false);
  assert.match(allText(get('source-notice')), /1 个来源需要检查/);
  assert.match(allText(get('source-notice')), /其他来源仍在后台扫描/);
});

test('an offline source outside the selected scope does not obscure a connected source', () => {
  const {run, get} = app();
  run("state.connected = true; state.source = 'one'; state.sources = " + JSON.stringify([item(), item('offline', {id: 'two'})]) + "; renderSourceNotice()");
  assert.equal(get('source-notice').hidden, true);
});

test('metadata backfill is visible without claiming a new directory scan', () => {
  const {run, get} = app();
  run("state.connected = true; state.sources = " + JSON.stringify([item('ready', {total: 40, metadata_pending: 30, metadata_ready: 10})]) + "; renderSourceNotice()");
  assert.equal(get('source-notice').hidden, false);
  assert.match(allText(get('source-notice')), /补齐照片日期和尺寸/);
  assert.match(allText(get('source-notice')), /30 张/);
  assert.match(allText(get('source-notice')), /可以继续浏览/);
  assert.doesNotMatch(allText(get('source-notice')), /已发现 0 张/);
});

test('offline metadata queues retain the reconnect action', () => {
  const {run, get, context} = app();
  const offline = item('offline', {total: 40, metadata_pending: 30});
  assert.equal(context.metadataBusy(offline), false);
  run("state.connected = true; state.source = 'one'; state.sources = " + JSON.stringify([offline]) + "; renderSourceNotice()");
  assert.match(allText(get('source-notice')), /重试连接/);
  assert.doesNotMatch(allText(get('source-notice')), /补齐照片日期/);
});

test('timeline paging restarts safely when background indexing changes its revision', async () => {
  const {run, context} = app();
  const calls = [];
  context.api = async path => {
    calls.push(path);
    if (calls.length === 1) throw Object.assign(new Error('Index changed'), {status: 409});
    return {items: [], total: 0, next: null, revision: 'new'};
  };
  await run("state.ready=true; state.connected=true; state.offset=60; state.photoRevision='old'; state.sort='timeline'; refreshPhotos()");
  assert.equal(calls.length, 2);
  assert.match(calls[0], /offset=60/);
  assert.match(calls[0], /revision=old/);
  assert.match(calls[1], /offset=0/);
  assert.doesNotMatch(calls[1], /revision=/);
  assert.equal(run("state.photoRevision"), 'new');
  assert.equal(run("state.photosError"), null);
});

test('a late paginated response cannot replace a newly opened timeline', async () => {
  const {context, run, get} = app();
  let finish;
  context.api = () => new Promise(resolve => { finish = resolve; });
  const legacy = run("state.ready=true; state.connected=true; state.sort='name'; refreshPhotos()");
  get('grid').children = ['timeline-marker'];
  await run("photoTimeline={active:true,start:async()=>{}}; state.sort='timeline'; refreshPhotos()");
  finish({items: [], total: 999, next: null, revision: 'old'});
  await legacy;
  assert.equal(run('state.total'), 0);
  assert.deepEqual(get('grid').children, ['timeline-marker']);
});

test('sorting root loose photos never overwrites the source total', async () => {
  const {context, run, get} = app();
  context.api = async () => ({items:[],total:2,next:null,revision:'1'});
  get('sidebar-count').textContent = '100';
  await run("state.ready=true; state.connected=true; state.sort='name'; state.source='one'; state.sources=[{id:'one',name:'来源',state:'ready',total:100}]; state.direct=true; state.albumRoute={photos:'direct'}; refreshPhotos()");
  assert.equal(run('state.sources[0].total'),100);
  assert.equal(get('sidebar-count').textContent,'100');
  assert.equal(get('total').textContent,'2');
});

test('returning from settings retains photo filters and requests anchored refresh', () => {
  const {context, run} = app(), calls = [];
  context.window = {scrollY:0, scrollTo() {}};
  context.document.body = {classList:{remove() {}, toggle() {}}};
  context.syncAlbumUpdates = () => {};
  context.AlbumRoutes = {parse:() => ({source:'one',path:'trip',photos:'all'})};
  context.refreshAlbums = async () => {};
  context.refreshPhotos = async preserve => calls.push(preserve);
  run("location.hash='#albums?source=one&path=trip&photos=all'; state.routeKey='#settings'; returnFromSettings=location.hash; state.ready=true; state.albumRoute={source:'one',path:'trip',photos:'all'}; state.query='猫'; state.sort='name'; photoTimeline={visibility(){}}; renderPage()");
  assert.equal(run('state.query'),'猫');
  assert.equal(run('state.sort'),'name');
  assert.deepEqual(calls,[true]);
});

test('original viewing remains inside the viewer and resets to fitted preview', () => {
  const {get,run} = app();
  run("state.items=[{id:'abc',name:'IMG_E9281.HEIC'}];state.selected=0;setPhotoView(true)");
  assert.equal(get('photo').src,'/photo-album/view-original/abc');
  assert.equal(get('original')['aria-pressed'],'true');
  assert.equal(get('original').textContent,'适应窗口');
  assert.match(get('original-message').textContent,/JPEG/);
  get('photo').onload(); assert.equal(get('photo-loading').hidden,true);
  run('setPhotoView(false)');
  assert.equal(get('photo').src,'/photo-album/preview/abc');
  assert.equal(get('original-message').hidden,true);
  assert.equal(get('original')['aria-pressed'],'false');
  get('photo').onerror(); assert.match(get('photo-loading').textContent,/暂时无法显示/);
});
