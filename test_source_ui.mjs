import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('web/app.js', import.meta.url), 'utf8').split("\n$('all').onclick")[0];
function app() {
  class Node {
    constructor(tag = '') { this.tagName = tag; this.children = []; this.dataset = {}; this.hidden = false; this.textContent = ''; this.classList = {toggle() {}}; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; this.textContent = ''; }
  }
  const nodes = new Map();
  const get = id => { if (!nodes.has(id)) nodes.set(id, new Node()); return nodes.get(id); };
  const context = vm.createContext({
    IntersectionObserver: class {},
    document: {getElementById: get, createElement: tag => new Node(tag), createTextNode: text => ({textContent: text})},
    location: {origin: 'http://localhost', href: 'http://localhost/photo-album/'}, URL,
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
