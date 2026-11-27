const $ = (id) => document.getElementById(id);
const service = '/photo-album/';
function savedSource() { try { return localStorage.getItem('luz.source') || ''; } catch { return ''; } }
const state = {source: savedSource(), sources: [], host: '', album: '', direct: false, albumRoute: null, favorites: false, favoritesRevision: '', favoriteDirty: false, routeKey: null, query: '', sort: 'timeline', offset: 0, next: null, total: 0, items: [], selected: 0, originalView: false, request: 0, ready: false, revision: '', photoRevision: '', edit: '', removing: '', directory: '', directoryNext: null, connected: false, connectionError: null, photosError: null, loadingPhotos: false, sourceBusy: false, removeBusy: false, suggestedName: '', galleryDirty: false};
let photoTimeline, albumBrowser, favoriteControl, albumEditor, photoEditor, photoMaps;
let activeImages = 0;
const imageQueue = [];
const observer = new IntersectionObserver((entries) => {
  for (const entry of entries) if (entry.isIntersecting) { observer.unobserve(entry.target); imageQueue.push(entry.target); }
  loadImages();
}, {rootMargin: '250px'});
function loadImages() {
  while (activeImages < 4 && imageQueue.length) {
    const img = imageQueue.shift();
    if (!img.isConnected) continue;
    activeImages++;
    const finished = (failed) => {
      img.onload = img.onerror = null;
      const label = img.parentElement?.querySelector('span');
      if (failed) { if (label) label.textContent = '预览暂不可用 · 点击查看'; }
      else { img.classList.add('loaded'); if (label) label.hidden = true; }
      activeImages--;
      loadImages();
    };
    img.onload = () => finished(false);
    img.onerror = () => finished(true);
    img.src = img.dataset.src;
  }
}
let sessionRefresh;
function refreshSession() {
  sessionRefresh ??= fetch('/sso_refresh', {method: 'POST', credentials: 'same-origin', cache: 'no-store'})
    .then((response) => response.ok).catch(() => false).finally(() => { sessionRefresh = undefined; });
  return sessionRefresh;
}
async function api(path, body, signal) {
  const options = {signal, credentials: 'same-origin', cache: 'no-store'};
  if (body !== undefined) { options.method = 'POST'; options.headers = {'Content-Type': 'application/json'}; options.body = JSON.stringify(body); }
  const request = () => fetch(service + 'api/' + path, options);
  let response = await request();
  if (response.status === 401 && await refreshSession()) response = await request();
  const data = await response.json();
  if (response.status === 401) {
    const error = new Error('请使用相册所有者的 BuckyOS 账号登录。');
    error.login = data.login_url || true;
    throw error;
  }
  if (!response.ok) {
    const error = new Error(data.error || '相册暂时无法连接，请稍后刷新。');
    error.sourceId = data.source_id;
    error.status = response.status;
    throw error;
  }
  return data;
}

function message(text, login = false, title = '暂时无法读取照片') {
  const stamp = JSON.stringify([text, login, title]);
  $('message').hidden = !text;
  if ($('message').dataset.stamp === stamp) return;
  $('message').dataset.stamp = stamp;
  $('message').replaceChildren();
  if (!text) return;
  $('message').dataset.kind = 'error';
  $('message').append(element('h2', login ? '登录后，继续拾光' : title), element('p', text));
  if (login) {
    const link = element('a', '登录 BuckyOS');
    const url = new URL('/login', location.origin);
    url.searchParams.set('redirect_url', location.href);
    link.href = typeof login === 'string' ? login : url.href;
    link.target = '_top';
    $('message').append(link);
  } else $('message').append(button('重新连接', () => refreshStatus(true), 'primary'));
}
function errorText(error) {
  return error instanceof TypeError ? '暂时无法连接。请确认运行 Luz 的电脑在线，然后重试。' : error.message;
}
function galleryEmptyState(sources, sourceId, query, album) {
  const selected = sources.filter(source => !sourceId || source.id === sourceId);
  const busy = selected.filter(source => ['queued', 'scanning'].includes(source.state));
  const unavailable = selected.filter(source => ['offline', 'error'].includes(source.state));
  if (!sources.length) return {kind: 'welcome', title: '给回忆一个入口', text: '连接电脑上的照片文件夹，让熟悉的画面在这里相遇。原图保留原位，无需上传或复制。', action: 'add', label: '添加第一个照片来源'};
  if (query) return {kind: 'search', title: '暂时没有找到这段回忆', text: '试试其他照片名或文件夹名。' + (busy.length ? '扫描还在继续，更多照片会陆续出现。' : ''), action: 'clear', label: '清除搜索'};
  if (busy.length) {
    const scanning = busy.some(source => source.state === 'scanning');
    return {kind: 'scanning', title: scanning ? '正在寻找你的照片' : '照片来源已加入，等待扫描', text: scanning ? '已发现 ' + busy.reduce((sum, source) => sum + source.scanned, 0).toLocaleString() + ' 张照片。扫描会在后台继续，你可以离开这个页面。' : 'Luz 会自动开始扫描，无需重复添加。', action: 'manage', label: '查看扫描状态'};
  }
  if (unavailable.length) return {kind: 'offline', title: '先让照片目录重新连接', text: '请检查运行 Luz 的电脑上的磁盘和目录。已有照片记录会保留；有缓存的预览仍可浏览。', action: sourceId ? 'scan' : 'manage', label: sourceId ? '重试连接' : '检查照片来源'};
  if (album) return {kind: 'empty', title: '这个文件夹还没有照片', text: '这里显示当前文件夹及子文件夹中已收录的照片。可以返回来源查看其他文件夹。', action: 'root', label: '查看这个来源'};
  return {kind: 'empty', title: '目录已连接，还没有发现照片', text: '本次扫描已完成。支持 JPG、PNG、HEIC 等图片格式。' + (selected.length === 1 && !selected[0].recursive ? '这个来源只读取当前文件夹，不包含子文件夹。' : '确认照片在所选目录中，加入新照片后可以检查更新。'), action: 'manage', label: '管理照片来源'};
}
function clearSearch() {
  clearTimeout(debounce);
  state.query = $('search').value = '';
  state.offset = 0;
  refreshPhotos();
}
function renderGalleryState() {
  albumEditor?.renderFacts();
  if (state.albumRoute && !state.albumRoute.photos) return;
  $('gallery-toolbar').hidden = !state.ready || !state.sources.length;
  $('pagination').hidden = photoTimeline?.active || !state.items.length;
  if (state.connectionError || state.photosError) {
    const error = state.connectionError || state.photosError;
    message(errorText(error), error.login);
    return;
  }
  if (!state.ready || (state.loadingPhotos && !state.items.length)) {
    if ($('message').dataset.stamp === 'loading') return;
    $('message').dataset.stamp = 'loading';
    $('message').hidden = false;
    $('message').dataset.kind = 'loading';
    $('message').replaceChildren(element('div', '', 'loading-orbit'), element('h2', '正在打开你的相册'), element('p', '连接照片来源，稍等片刻。'));
    return;
  }
  if (state.items.length) { message(''); return; }
  const empty = state.favorites ? {kind:'favorites', title:state.query ? '没有找到匹配的收藏' : '把喜欢的画面留在这里', text:state.query ? '换个关键词，或清除搜索再看看。' : '打开一张照片，点击星标或按 F 收藏。收藏随照片目录保存，原照片保持不变。', label:state.query ? '清除搜索' : '去浏览照片', action:state.query ? 'clear' : 'photos'} : galleryEmptyState(state.sources, state.source, state.query, state.album);
  const stamp = JSON.stringify([state.source, empty]);
  if ($('message').dataset.stamp === stamp) return;
  $('message').dataset.stamp = stamp;
  const actions = {photos: () => selectScope(state.source), add: () => { openSettings(); openSource(); }, clear: clearSearch, manage: openSettings, scan: () => requestScan(state.source), root: () => selectScope(state.source)};
  $('message').hidden = false;
  $('message').dataset.kind = empty.kind;
  const image = document.createElement('img');
  image.src = 'icon.svg?v=0.1.4';
  image.alt = '';
  image.width = image.height = 64;
  $('message').replaceChildren(empty.kind === 'scanning' ? element('div', '', 'loading-orbit') : image, element('h2', empty.title), element('p', empty.text));
  if (empty.kind === 'welcome') {
    const steps = element('ol', '', 'onboarding-steps');
    ['选择照片目录', '自动整理照片', '随时重温回忆'].forEach((text, index) => {
      const step = element('li');
      step.append(element('b', '0' + (index + 1)), document.createTextNode(text));
      steps.append(step);
    });
    $('message').append(steps);
  }
  $('message').append(button(empty.label, actions[empty.action], 'primary'));
}
function metadataBusy(source) {
  return source.metadata_pending > 0 && source.state !== 'offline';
}
function metadataSummary(source) {
  return '日期与尺寸：已整理 ' + (source.metadata_ready || 0).toLocaleString() + ' 张，' + (source.metadata_pending || 0).toLocaleString() + ' 张待处理。可以继续浏览。';
}
function renderSourceNotice() {
  const selected = state.sources.filter(source => !state.source || source.id === state.source);
  const unavailable = selected.filter(source => ['offline', 'error'].includes(source.state));
  const busy = selected.filter(source => ['queued', 'scanning'].includes(source.state) || metadataBusy(source));
  const notice = $('source-notice');
  const stamp = JSON.stringify([state.connected, state.source, selected.map(source => [source.id, source.state, source.scanned, source.metadata_pending, source.metadata_ready])]);
  if (notice.dataset.stamp === stamp) return;
  notice.dataset.stamp = stamp;
  notice.hidden = !state.connected || (!unavailable.length && !busy.length);
  notice.replaceChildren();
  if (notice.hidden) return;
  notice.classList.toggle('needs-attention', unavailable.length > 0);
  const copy = element('div');
  copy.append(element('strong', unavailable.length ? (state.source ? statusLabel(selected[0]) : unavailable.length + ' 个来源需要检查') : (state.source ? '正在整理这个来源' : busy.length + ' 个来源正在整理')));
  copy.append(element('p', unavailable.length ? '已有照片记录和缓存预览会保留。检查磁盘连接后，可重试扫描。' + (busy.length ? '其他来源仍在后台扫描。' : '') : !busy.some(source => ['queued', 'scanning'].includes(source.state)) ? '正在补齐照片日期和尺寸，剩余 ' + busy.reduce((sum, source) => sum + (source.metadata_pending || 0), 0).toLocaleString() + ' 张。已有照片可以继续浏览，时间排序会逐步完善。' : '已发现 ' + busy.reduce((sum, source) => sum + (source.state === 'scanning' ? source.scanned : 0), 0).toLocaleString() + ' 张照片，扫描会在后台继续。'));
  notice.append(element('span', unavailable.length ? '!' : '◌', 'notice-symbol'), copy, button(state.source && unavailable.length ? '重试连接' : '查看来源', state.source && unavailable.length ? () => requestScan(state.source) : openSettings));
}
function feedback(text) {
  $('settings-feedback').textContent = text;
  $('settings-feedback').hidden = !text;
}
async function requestScan(id) {
  if (!id) return;
  try {
    const source = await api('sources/' + id + '/scan', {});
    const current = state.sources.find(item => item.id === id);
    if (current) Object.assign(current, source);
    feedback('已请求检查照片更新，可以继续浏览。');
    await refreshStatus(true);
  } catch (error) {
    settingsError(error);
    message(errorText(error), error.login);
  }
}
function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}
function button(text, click, className = '') {
  const node = element('button', text, className);
  node.type = 'button';
  node.onclick = click;
  return node;
}
function rememberSource() { try { localStorage.setItem('luz.source', state.source); } catch {} }
function currentSource() { return state.sources.find((source) => source.id === state.source); }
function statusLabel(source) {
  if (source.state === 'ready' && metadataBusy(source)) return '整理照片信息';
  return {queued: '等待扫描', scanning: '扫描中', ready: '已连接', offline: '目录离线', error: '部分未完成'}[source.state] || '待检查';
}
function updateHeading() {
  const source = currentSource();
  $('heading').textContent = state.favorites ? '收藏' : state.album ? state.album.split('/').at(-1) : source ? source.name : '那些值得留住的时光';
  if (state.albumRoute?.photos && albumEditor?.data?.title) $('heading').textContent = albumEditor.data.title;
  $('breadcrumb').replaceChildren();
  if (state.album) {
    $('breadcrumb').append(button(source?.name || '照片来源', () => selectScope(state.source)));
    const parts = state.album.split('/');
    parts.forEach((name, index) => $('breadcrumb').append(document.createTextNode(' / '), button(name, () => selectScope(state.source, parts.slice(0, index + 1).join('/')))));
  }
  const count = source ? source.total : state.sources.reduce((total, item) => total + item.total, 0);
  $('total').textContent = (state.albumRoute?.photos || state.favorites ? state.total : count).toLocaleString();
  $('sidebar-count').textContent = count.toLocaleString();
  $('favorite-count').textContent = state.sources.filter(item => !state.source || item.id === state.source).reduce((sum, item) => sum + (item.favorite_total || 0), 0).toLocaleString();
  $('all').classList.toggle('selected', !state.albumRoute && !state.favorites && location.hash !== '#settings');
  $('source').textContent = source ? '照片来源：' + source.root + ' · 原文件只读' : '原照片保留原位 · 索引每 30 分钟自动检查更新';
  if (state.albumRoute?.photos) {
    const route = state.albumRoute;
    $('breadcrumb').replaceChildren(button('相册', () => { location.hash = AlbumRoutes.url({source: route.source, mode: route.mode}); }));
    const parts = route.path ? route.path.split('/') : [];
    for (let i = 0; i <= parts.length; i++) $('breadcrumb').append(document.createTextNode(' / '), button(i ? parts[i - 1] : source?.name || '照片来源', () => { location.hash = AlbumRoutes.url({source: route.source, path: parts.slice(0, i).join('/'), mode: route.mode}); }));
  }
  renderSourceNotice();
  albumEditor?.renderFacts();
}
async function selectScope(source = '', album = '', view = '') {
  state.source = source;
  state.album = album;
  state.offset = 0;
  state.items = [];
  state.photosError = null;
  rememberSource();
  $('source-select').value = source;
  $('grid').replaceChildren();
  if ($('viewer').open) $('viewer').close();
  document.body.classList.remove('menu-open');
  state.direct = false;
  const hash = view === 'favorites' ? '#favorites' : '';
  if (location.hash !== hash) { location.hash = hash; return; }
  updateHeading();
  await Promise.all([refreshAlbums(), refreshPhotos()]);
}
async function refreshAlbums(force = false) {
  $('albums').replaceChildren();
  for (const source of state.sources) $('albums').append(button(source.name, () => { location.hash = AlbumRoutes.url({source: source.id}); }));
  $('subalbums').replaceChildren();
  if (state.albumRoute && !state.albumRoute.photos && location.hash !== '#settings') await albumBrowser.load(state.albumRoute, force);
}
async function refreshPhotos(preserve = false) {
  if ((state.albumRoute && !state.albumRoute.photos) || location.hash === '#settings') return;
  if (photoTimeline && state.sort === 'timeline') {
    state.request++; observer.disconnect(); imageQueue.length = 0;
    state.photosError = null;
    state.loadingPhotos = true;
    renderGalleryState();
    await photoTimeline.start({source: state.source, album: state.album, q: state.query, direct: state.direct ? '1' : '0', favorites: state.favorites ? '1' : '0'}, preserve);
    return;
  }
  photoTimeline?.stop();
  const request = ++state.request;
  $('previous').disabled = $('next').disabled = true;
  $('grid').setAttribute('aria-busy', 'true');
  state.loadingPhotos = true;
  renderGalleryState();
  const params = new URLSearchParams({source: state.source, album: state.album, q: state.query, sort: state.sort, direct: state.direct ? '1' : '0', favorites: state.favorites ? '1' : '0', offset: String(state.offset)});
  if (state.offset && state.photoRevision && state.sort.startsWith('timeline')) params.set('revision', state.photoRevision);
  try {
    const result = await api('photos?' + params);
    if (request !== state.request) return;
    if (state.offset && !result.items.length) {
      state.offset = result.total ? Math.floor((result.total - 1) / 60) * 60 : 0;
      return refreshPhotos();
    }
    state.photosError = null;
    state.photoRevision = result.revision;
    state.items = result.items;
    state.total = result.total;
    if (state.albumRoute?.photos || state.favorites) $('total').textContent = result.total.toLocaleString();
    state.next = result.next;
    if (!state.query && !state.album && !state.direct && !state.favorites) {
      const selected = currentSource();
      if (selected) selected.total = result.total;
      $('total').textContent = result.total.toLocaleString();
      $('sidebar-count').textContent = result.total.toLocaleString();
    }
    observer.disconnect();
    imageQueue.length = 0;
    $('grid').replaceChildren();
    for (const [index, item] of result.items.entries()) {
      const card = button('', () => showPhoto(index), 'photo-card');
      card.setAttribute('aria-label', '查看 ' + item.name);
      card.dataset.photoId = item.id; card.dataset.favorite = String(!!item.favorite);
      const picture = element('div', '', 'photo-image');
      const placeholder = element('span', '正在生成预览');
      const img = document.createElement('img');
      img.alt = item.name;
      img.dataset.src = service + 'thumb/' + item.id;
      img.decoding = 'async';
      picture.append(placeholder, img);
      card.append(picture, element('span', item.name, 'photo-title'), element('span', (state.source ? '' : item.source_name + ' · ') + (item.folder || '根目录'), 'photo-folder'));
      $('grid').append(card);
      observer.observe(img);
    }
    state.loadingPhotos = false;
    renderGalleryState();
    $('summary').textContent = state.query ? '找到 ' + result.total.toLocaleString() + ' 张匹配的照片' : state.album ? '这个文件夹及子文件夹共有 ' + result.total.toLocaleString() + ' 张照片' : '走进熟悉的画面，重温每一段记忆。';
    $('previous').disabled = state.offset === 0;
    $('next').disabled = result.next === null;
    $('page-info').textContent = result.total ? (state.offset + 1) + '–' + (state.offset + result.items.length) + ' / ' + result.total.toLocaleString() + ' 张' : '0 张照片';
  } catch (error) {
    if (request === state.request && error.status === 409 && state.offset) {
      state.offset = 0;
      return refreshPhotos();
    }
    if (request === state.request) state.photosError = error;
  }
  finally { if (request === state.request) { state.loadingPhotos = false; $('grid').removeAttribute('aria-busy'); renderGalleryState(); } }
}
function renderSources() {
  const select = $('source-select');
  select.replaceChildren(new Option('全部照片来源', ''));
  for (const source of state.sources) select.append(new Option(source.name + (source.state === 'offline' ? ' · 离线' : ''), source.id));
  select.append(new Option('管理照片来源…', '__settings'));
  select.value = state.source;
  const unavailable = state.sources.filter(source => ['offline', 'error'].includes(source.state)).length;
  const scanning = state.sources.filter(source => ['queued', 'scanning'].includes(source.state) || metadataBusy(source)).length;
  $('connection').textContent = state.sources.length ? state.sources.length + ' 个来源' + (scanning ? ' · 正在整理' : '') + (unavailable ? ' · 需要检查' : '') : '尚未添加来源';
  $('settings-host').textContent = '照片所在的电脑 · ' + state.host;
  $('settings-loading').hidden = true;
  $('sources-empty').hidden = state.sources.length > 0;
  $('settings-note').hidden = state.sources.length === 0;
  $('settings-stats').hidden = state.sources.length === 0;
  $('settings-source-count').textContent = state.sources.length.toLocaleString();
  $('settings-photo-count').textContent = state.sources.reduce((sum, source) => sum + source.total, 0).toLocaleString();
  $('settings-attention-count').textContent = (unavailable || scanning).toLocaleString();
  $('settings-attention-label').textContent = unavailable ? '需要检查' : scanning ? '正在整理' : '需要检查';
  for (const id of ['add-source', 'add-first-source', 'source-select']) $(id).disabled = !state.connected;
  const focused = document.activeElement;
  const restoreId = focused?.dataset.sourceId, restoreAction = focused?.dataset.action;
  const stamp = JSON.stringify([state.host, state.sources]);
  if ($('sources-list').dataset.stamp === stamp) return;
  $('sources-list').dataset.stamp = stamp;
  $('sources-list').replaceChildren();
  for (const source of state.sources) {
    const card = element('article', '', 'source-card ' + source.state);
    card.id = 'source-card-' + source.id;
    const top = element('div', '', 'source-card-top');
    const title = element('div');
    title.append(element('h2', source.name), element('p', source.root, 'source-path'));
    top.append(element('span', '▱', 'source-symbol'), title, element('span', statusLabel(source), 'source-state ' + source.state));
    const busy = ['queued', 'scanning'].includes(source.state);
    const metrics = element('div', '', 'source-metrics');
    metrics.append(element('strong', source.total.toLocaleString()), element('span', '张已收录'), element('span', source.recursive ? '包含子文件夹' : '仅当前文件夹', 'source-scope'));
    card.append(top, metrics);
    if (busy) {
      const progress = element('div', '', 'scan-progress');
      progress.setAttribute('role', 'progressbar');
      progress.setAttribute('aria-label', source.state === 'queued' ? '等待扫描' : '正在扫描，已发现 ' + source.scanned.toLocaleString() + ' 张照片');
      progress.append(element('span'));
      card.append(progress, element('p', source.state === 'queued' ? '即将自动开始扫描，无需重复添加。' : '本次已发现 ' + source.scanned.toLocaleString() + ' 张 · 可以离开页面，扫描会继续。', 'source-meta'));
    } else {
      const recent = source.last_scan ? new Date(source.last_scan * 1000).toLocaleString('zh-CN') : '尚未完成';
      card.append(element('p', '最近检查：' + recent, 'source-meta'));
    }
    if (source.metadata_pending) card.append(element('p', metadataSummary(source), 'source-meta'));
    if (source.metadata_failed) card.append(element('p', source.metadata_failed.toLocaleString() + ' 张照片未能读取完整信息，已保留可用日期。检查更新可重试。', 'source-warning'));
    if (source.error) card.append(element('p', source.error + ' 已有照片记录和缓存预览会保留。', 'source-warning'));
    else if (!busy && !source.total) card.append(element('p', '目录已连接，暂未发现支持的照片。可确认目录和子文件夹范围后检查更新。', 'source-empty-hint'));
    const actions = element('div', '', 'source-actions');
    const view = button(source.total ? '浏览照片' : busy ? '查看扫描中的相册' : '打开相册', () => selectScope(source.id), 'source-view');
    const scan = button(['offline', 'error'].includes(source.state) ? '重试连接' : '检查更新', () => requestScan(source.id));
    scan.disabled = busy;
    const edit = button('编辑名称', () => openSource(source));
    const remove = button('移除来源', () => openRemove(source), 'danger-text');
    for (const [name, node] of [['view', view], ['scan', scan], ['edit', edit], ['remove', remove]]) {
      node.dataset.sourceId = source.id;
      node.dataset.action = name;
      actions.append(node);
      if (restoreId === source.id && restoreAction === name) requestAnimationFrame(() => node.focus({preventScroll: true}));
    }
    card.append(actions);
    $('sources-list').append(card);
  }
}
let statusFlight;
let lastStatusCheck = 0;
function refreshStatus(force = false) {
  if (statusFlight) return statusFlight.then(() => force ? refreshStatus(true) : undefined);
  statusFlight = (async () => {
    lastStatusCheck = Date.now();
    try {
      const status = await api('status');
      const changed = status.revision !== state.revision;
      const favoritesChanged = state.favoritesRevision !== (status.favorites_revision || '');
      const first = !state.ready;
      state.connected = true;
      state.connectionError = null;
      state.ready = true;
      const removedSource = state.sources.some(source => !status.sources.some(current => current.id === source.id));
      state.sources = status.sources;
      state.host = status.host;
      state.favoritesRevision = status.favorites_revision || '';
      if (state.source && !currentSource()) {
        state.source = ''; state.album = ''; state.direct = false; state.offset = 0; rememberSource();
        if (state.albumRoute) {
          state.albumRoute = AlbumRoutes.parse(AlbumRoutes.url({mode: state.albumRoute.mode}));
          if (location.hash === '#settings') returnFromSettings = AlbumRoutes.url(state.albumRoute);
          else location.hash = AlbumRoutes.url(state.albumRoute);
        }
      }
      if ($('viewer').open && !state.sources.some((source) => source.id === state.items[state.selected]?.source_id)) $('viewer').close();
      renderSources();
      renderFavoriteStorage(status.favorite_migration);
      updateHeading();
      $('settings-error').hidden = true;
      if (force || changed || favoritesChanged || first || state.galleryDirty) {
        if ($('viewer').open) state.galleryDirty = true;
        else if (state.albumRoute && !state.albumRoute.photos && !force && !first && !removedSource && albumBrowser?.result) { state.galleryDirty = false; albumBrowser.changed(); }
        else if (photoTimeline?.active && !force && !first && !removedSource && state.total && (!state.source || currentSource())) {
          state.galleryDirty = false;
          photoTimeline.changed(favoritesChanged && !changed ? '收藏已更新，刷新后同步' : undefined);
        } else { state.galleryDirty = false; await Promise.all([refreshAlbums(force), refreshPhotos(force)]); }
      }
      renderGalleryState();
      state.revision = status.revision;
      state.ready = true;
    } catch (error) {
      state.connected = false;
      state.connectionError = error;
      if (state.albumRoute && !state.albumRoute.photos && location.hash !== '#settings') albumBrowser.showError(error, state.albumRoute, () => refreshStatus(true));
      for (const id of ['add-source', 'add-first-source', 'source-select']) $(id).disabled = true;
      $('settings-loading').hidden = true;
      $('connection').textContent = error.login ? '需要登录' : '连接暂不可用';
      settingsError(error);
      renderGalleryState();
    }
  })().finally(() => { statusFlight = undefined; });
  return statusFlight;
}
function renderFavoriteStorage(info = {}) {
  const pending = info.pending || 0, issues = info.folder_issues || 0;
  $('favorite-storage-title').textContent = pending ? `${pending} 条旧收藏等待迁移` : issues || info.error ? '收藏数据需要检查' : '收藏随照片保存';
  $('favorite-storage-detail').textContent = info.error || (pending ? '旧记录和迁移备份均已保留。连接磁盘并允许写入元数据后可继续，迁移完成前不会移除来源。' : '收藏保存在照片目录的 .album 中。复制或备份目录时包含它，重新导入即可恢复；原图不变。');
  $('favorite-migration-issues').replaceChildren();
  for (const issue of info.issues || []) $('favorite-migration-issues').append(element('p', `${issue.path || '来源根目录'}：${issue.error}`, 'muted'));
  $('retry-favorite-migration').hidden = !pending && !issues && !info.error;
}
$('retry-favorite-migration').onclick = async () => {
  $('retry-favorite-migration').disabled = true;
  try { await api('favorites/migrate', {}); feedback('已安排检查收藏和照片来源。'); await refreshStatus(true); }
  catch (error) { settingsError(error); }
  finally { $('retry-favorite-migration').disabled = false; }
};

function settingsError(error) {
  $('settings-error').hidden = false;
  $('settings-error').replaceChildren(element('span', errorText(error)));
  if (error.login) {
    const link = element('a', '登录 BuckyOS');
    link.href = typeof error.login === 'string' ? error.login : '/login?redirect_url=' + encodeURIComponent(location.href);
    link.target = '_top';
    $('settings-error').append(link);
  } else $('settings-error').append(button('重试', () => refreshStatus(true)));
}
let galleryScroll = 0, returnFromSettings = '';
function openSettings() { location.hash = 'settings'; }
function renderPage() {
  const settings = location.hash === '#settings', route = AlbumRoutes.parse(location.hash), favorites = location.hash === '#favorites';
  const changed = state.routeKey !== location.hash;
  const restoring = !settings && state.routeKey === '#settings' && location.hash === returnFromSettings;
  if (settings && state.routeKey !== '#settings') { galleryScroll = window.scrollY; returnFromSettings = state.routeKey || ''; albumBrowser?.leave(); }
  if (!settings) {
    if (changed && $('viewer').open) $('viewer').close();
    if (changed && state.albumRoute && !state.albumRoute.photos && (!route || route.photos)) albumBrowser?.leave();
    const previous = state.albumRoute, previousFavorites = state.favorites;
    state.favorites = favorites;
    state.albumRoute = route;
    if (route) { state.source = route.source; state.album = route.photos ? route.path || '' : ''; state.direct = route.photos === 'direct'; rememberSource(); $('source-select').value = state.source; }
    else if (previous) { state.album = ''; state.direct = false; }
    if (changed && !restoring && (previous?.photos || route?.photos || previousFavorites !== favorites)) { state.query = $('search').value = ''; state.sort = $('sort').value = 'timeline'; state.offset = 0; state.items = []; state.total = 0; }
  }
  const photos = !settings && (!route || !!route.photos);
  $('gallery-page').hidden = !photos;
  $('album-page').hidden = settings || !route || !!route.photos;
  $('settings-page').hidden = !settings;
  if (settings && changed) photoMaps?.loadSettings();
  $('back-gallery').textContent = returnFromSettings === '#favorites' ? '返回收藏' : returnFromSettings.startsWith('#albums') ? '返回相册' : '返回照片';
  const compact = !settings && !!route?.source && route.path !== null;
  document.body.classList.toggle('compact-album', compact);
  $('album-actions').hidden = !compact;
  if (changed) { document.body.classList.remove('album-filters-open'); $('album-browse-toggle').setAttribute('aria-expanded','false'); }
  $('collection-actions').hidden = !!route?.photos;
  $('settings-button').setAttribute('aria-pressed', String(settings));
  $('albums-nav').classList.toggle('selected', !!route);
  $('favorites-nav').classList.toggle('selected', favorites);
  for (const [id, selected] of [['mobile-photos', photos && !route && !favorites], ['mobile-albums', !!route], ['mobile-favorites', favorites], ['mobile-settings', settings]]) $(id).classList.toggle('selected', selected);
  document.body.classList.remove('menu-open');
  if (settings) window.scrollTo({top: 0});
  else if (state.routeKey === '#settings') window.scrollTo({top: galleryScroll});
  if (!photos && !settings) { state.request++; observer.disconnect(); imageQueue.length = 0; photoTimeline?.stop(); }
  photoTimeline?.visibility(photos);
  syncSidebar();
  state.routeKey = location.hash;
  albumEditor?.context(route, settings); syncAlbumUpdates();
  updateHeading(); renderGalleryState();
  if (changed && state.ready && !settings) Promise.all([refreshAlbums(), refreshPhotos(restoring)]);
}
function openSource(source) {
  if (!state.connected || state.sourceBusy) return;
  directoryRequest++;
  state.suggestedName = '';
  state.edit = source?.id || '';
  $('source-form').reset();
  $('source-dialog-title').textContent = source ? '编辑来源名称' : '添加照片来源';
  $('source-name').value = source?.name || '';
  $('source-path').value = source?.root || '';
  $('source-fields').disabled = false;
  $('source-path').required = !source;
  $('path-fields').hidden = !!source;
  $('recursive-field').hidden = !!source;
  $('source-import-hint').hidden = !!source;
  $('source-recursive').checked = true;
  $('browse-panel').hidden = true;
  $('source-error').hidden = true;
  $('save-source').disabled = false;
  $('save-source').textContent = source ? '保存名称' : '添加来源';
  $('source-host').textContent = source ? '修改名称不会改变照片的位置。' : '照片所在的电脑：' + state.host + '。手机访问时也选择这台电脑的目录。';
  $('source-dialog').showModal();
  (source ? $('source-name') : $('source-path')).focus();
}
let directoryRequest = 0;
async function browseDirectory(path = '', append = false) {
  const request = ++directoryRequest;
  $('browse-panel').hidden = false;
  $('browse-error').hidden = true;
  $('use-directory').disabled = true;
  $('directory-more').disabled = true;
  $('directory-up').disabled = true;
  $('directory-note').hidden = true;
  $('directories').setAttribute('aria-busy', 'true');
  $('directory-location').textContent = path || '选择照片所在的磁盘';
  if (!append) { $('directories').replaceChildren(element('p', '正在读取目录…')); state.directory = null; }
  try {
    const result = await api('directories?' + new URLSearchParams({path, offset: append ? state.directoryNext : 0}));
    if (request !== directoryRequest) return;
    state.directory = result.path;
    state.directoryNext = result.next;
    $('directory-location').textContent = result.path || '选择这台电脑上的磁盘';
    $('directory-up').disabled = result.parent === null;
    $('directory-up').onclick = () => browseDirectory(result.parent);
    if (!append) $('directories').replaceChildren();
    for (const item of result.items) $('directories').append(button('▱ ' + item.name, () => browseDirectory(item.path), 'directory-item'));
    if (!$('directories').children.length) $('directories').append(element('p', '这个目录没有可浏览的子文件夹。', 'muted'));
    $('directory-more').hidden = result.next === null;
    $('directory-more').disabled = false;
    $('use-directory').disabled = !result.path;
    $('directory-note').hidden = !result.inaccessible;
    $('directory-note').textContent = result.inaccessible ? result.inaccessible + ' 个无法读取的目录未列出。' : '';
  } catch (error) {
    if (request !== directoryRequest) return;
    if (!append) $('directories').replaceChildren();
    $('browse-error').textContent = error.message;
    $('browse-error').hidden = false;
    $('directory-location').textContent = path || '磁盘列表';
    $('directory-more').hidden = true;
  } finally { if (request === directoryRequest) $('directories').removeAttribute('aria-busy'); }
}
function openRemove(source) {
  state.removing = source.id;
  $('remove-title').textContent = '从 Luz 移除“' + source.name + '”？';
  $('remove-path').textContent = source.root;
  $('remove-count').textContent = '将从 Luz 移除 ' + source.total.toLocaleString() + ' 张照片的记录。以后可重新添加此目录。';
  $('remove-error').hidden = true;
  $('confirm-remove').disabled = false;
  $('remove-dialog').showModal();
}

let legacyReturn;
function setPhotoView(original) {
  const item = state.items[state.selected];
  if (!item) return;
  state.originalView = original;
  $('original').textContent = original ? '适应窗口' : '查看原图';
  $('original').setAttribute('aria-pressed', String(original));
  $('photo-container').classList.toggle('original-size', original);
  $('photo-container').scrollTop = $('photo-container').scrollLeft = 0;
  $('original-message').hidden = !original;
  const converted = !/\.(jpe?g|png|webp|gif)$/i.test(item.name);
  $('original-message').textContent = original ? (converted ? '原尺寸 JPEG 展示 · 滚动或滑动查看细节；下载保留原文件格式。' : '原尺寸展示 · 滚动或滑动查看细节。') : '';
  $('photo-loading').textContent = original ? '正在读取原尺寸照片…' : '正在读取照片…';
  $('photo-loading').hidden = false;
  $('photo').hidden = true;
  $('photo').onload = () => { $('photo').hidden = false; $('photo-loading').hidden = true; };
  $('photo').onerror = () => { $('photo-loading').textContent = '这张照片暂时无法显示。请检查来源目录或磁盘连接后重试。'; };
  $('photo').src = `${service}${original ? 'view-original' : 'preview'}/${item.id}`;
}

function showPhoto(index) {
  if (!state.items.length) return;
  state.selected = Math.max(0, Math.min(index, state.items.length - 1));
  const item = state.items[state.selected];
  $('photo-name').textContent = item.name;
  $('download-original').href = `${service}original/${item.id}?download=1`;
  $('photo').alt = item.name;
  setPhotoView(false);
  $('photo-position').textContent = `${state.offset + state.selected + 1} / ${state.total.toLocaleString()}`;
  $('photo-prev').disabled = state.selected === 0 && state.offset === 0;
  $('photo-next').disabled = state.selected === state.items.length - 1 && state.next === null;
  if (!$('viewer').open) { legacyReturn = {scroll:window.scrollY,focus:document.activeElement}; $('viewer').showModal(); }
  document.body.classList.add('viewer-open'); favoriteControl?.show(item); photoEditor?.show(item); albumEditor?.showPhoto(item);
}

async function stepPhoto(direction) {
  if (albumBrowser?.viewer) return albumBrowser.step(direction);
  if (photoTimeline?.active) return photoTimeline.step(direction);
  const index = state.selected + direction;
  if (index >= 0 && index < state.items.length) return showPhoto(index);
  if (direction > 0 && state.next !== null) {
    state.offset = state.next;
    await refreshPhotos();
    if ($('viewer').open) showPhoto(0);
  } else if (direction < 0 && state.offset > 0) {
    state.offset = Math.max(0, state.offset - 60);
    await refreshPhotos();
    if ($('viewer').open) showPhoto(state.items.length - 1);
  }
}


function syncSidebar() {
  if (typeof window === 'undefined' || !window.matchMedia) return;
  const mobile = window.matchMedia('(max-width:720px)').matches, opened = document.body.classList.contains('menu-open');
  $('sidebar').inert = mobile && !opened;
  $('menu').setAttribute('aria-expanded', String(opened));
}
function gridKeyboard(event) {
  if (!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key) || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const card = event.target.closest('button[data-photo-id],button.album-card');
  if (!card || card.classList.contains('timeline-photo')) return;
  const cards = [...card.parentElement.children].filter(node => node.tagName === 'BUTTON'), index = cards.indexOf(card);
  const columns = cards.filter(node => Math.abs(node.offsetTop - cards[0].offsetTop) < 2).length || 1;
  const next = index + ({ArrowLeft:-1,ArrowRight:1,ArrowUp:-columns,ArrowDown:columns}[event.key]);
  event.preventDefault(); cards[next]?.focus();
}
$('all').onclick = () => selectScope(state.source);
$('brand').onclick = (event) => { event.preventDefault(); selectScope(); };
$('source-select').onchange = () => {
  if ($('source-select').value === '__settings') { $('source-select').value = state.source; openSettings(); }
  else if (state.albumRoute && location.hash !== '#settings') location.hash = AlbumRoutes.url({source: $('source-select').value, mode: state.albumRoute.mode});
  else selectScope($('source-select').value, '', state.favorites ? 'favorites' : '');
};
$('settings-button').onclick = openSettings;
$('connection').onclick = openSettings;
$('back-gallery').onclick = () => { location.hash = returnFromSettings; };
$('albums-nav').onclick = $('mobile-albums').onclick = () => { location.hash = AlbumRoutes.url({source: state.source}); };
$('mobile-photos').onclick = () => selectScope(state.source);
$('mobile-settings').onclick = openSettings;
$('favorites-nav').onclick = $('mobile-favorites').onclick = () => { location.hash = 'favorites'; };
$('back-album').onclick = () => {
  const route = state.albumRoute;
  if (route?.photos && albumBrowser.returnRoute !== location.hash) location.hash = albumBrowser.returnRoute;
  else location.hash = AlbumRoutes.url({source:route?.source,mode:route?.mode,path:route?.path?.includes('/') ? route.path.split('/').slice(0,-1).join('/') : null});
};
$('album-browse-toggle').onclick = () => { const open = document.body.classList.toggle('album-filters-open'); $('album-browse-toggle').setAttribute('aria-expanded',String(open)); };
function syncAlbumUpdates() {
  const route = state.albumRoute;
  $('album-update-action').hidden = !route || (route.photos ? $('timeline-update').hidden : $('album-update').hidden);
}
const albumUpdates = new MutationObserver(syncAlbumUpdates);
for (const id of ['timeline-update','album-update']) albumUpdates.observe($(id),{attributes:true,attributeFilter:['hidden']});
$('album-update-action').onclick = () => state.albumRoute?.photos ? $('apply-timeline-update').click() : $('album-reload').click();
window.addEventListener('hashchange', renderPage);
for (const id of ['add-source', 'add-first-source']) $(id).onclick = () => openSource();
function suggestSourceName() {
  const path = $('source-path').value.trim().replace(/^"(.*)"$/, '$1');
  const name = path.replace(/[\\/]+$/, '').split(/[\\/]/).at(-1) || '';
  const suggested = (/^[a-z]:$/i.test(name) ? name[0].toUpperCase() + ' 盘照片' : name).slice(0, 80);
  if (!$('source-name').value.trim() || $('source-name').value === state.suggestedName) {
    $('source-name').value = suggested;
    state.suggestedName = suggested;
  }
}
$('source-path').addEventListener('input', suggestSourceName);
$('source-path').addEventListener('blur', () => { $('source-path').value = $('source-path').value.trim().replace(/^"(.*)"$/, '$1'); suggestSourceName(); });
$('cancel-source').onclick = () => { if (!state.sourceBusy) $('source-dialog').close(); };
$('source-dialog').addEventListener('cancel', event => { if (state.sourceBusy) event.preventDefault(); });
$('source-dialog').addEventListener('close', () => { directoryRequest++; });
$('browse-source').onclick = () => browseDirectory($('source-path').value.trim());
$('directory-drives').onclick = () => browseDirectory('');
$('directory-more').onclick = () => browseDirectory(state.directory, true);
$('use-directory').onclick = () => {
  if (!state.directory) return;
  $('source-path').value = state.directory;
  suggestSourceName();
  directoryRequest++;
  $('browse-panel').hidden = true;
  $('source-name').focus();
};
$('source-form').onsubmit = async (event) => {
  event.preventDefault();
  if (state.sourceBusy) return;
  state.sourceBusy = true;
  $('source-fields').disabled = true;
  $('source-form').setAttribute('aria-busy', 'true');
  $('save-source').textContent = state.edit ? '正在保存…' : '正在连接目录…';
  $('source-error').hidden = true;
  const editing = state.edit;
  const name = $('source-name').value.trim();
  try {
    const source = editing ? await api('sources/' + editing + '/rename', {name}) : await api('sources', {path: $('source-path').value.trim().replace(/^"(.*)"$/, '$1'), name, recursive: $('source-recursive').checked});
    $('source-dialog').close();
    feedback(editing ? '已更新来源名称。' : '已添加“' + name + '”，Luz 会自动寻找照片。');
    await refreshStatus(true);
    const card = $('source-card-' + source.id);
    if (card) {
      card.classList.add('just-added');
      card.scrollIntoView({block: 'nearest', behavior: 'instant'});
    }
  } catch (error) {
    $('source-error').replaceChildren(element('span', errorText(error)));
    if (error.sourceId) $('source-error').append(button('前往已有来源', () => { $('source-dialog').close(); selectScope(error.sourceId); }));
    $('source-error').hidden = false;
    $('source-error').scrollIntoView({block: 'nearest'});
  } finally {
    state.sourceBusy = false;
    $('source-fields').disabled = false;
    $('source-form').removeAttribute('aria-busy');
    $('save-source').textContent = editing ? '保存名称' : '添加来源';
  }
};
$('cancel-remove').onclick = () => { if (!state.removeBusy) $('remove-dialog').close(); };
$('remove-dialog').addEventListener('cancel', event => { if (state.removeBusy) event.preventDefault(); });
$('confirm-remove').onclick = async () => {
  if (state.removeBusy) return;
  state.removeBusy = true;
  $('confirm-remove').disabled = $('cancel-remove').disabled = true;
  $('confirm-remove').textContent = '正在移除…';
  $('remove-error').hidden = true;
  try {
    await api('sources/' + state.removing + '/remove', {});
    $('remove-dialog').close();
    feedback('来源已移除，原照片仍保留在磁盘上。');
    await refreshStatus(true);
  } catch (error) { $('remove-error').textContent = errorText(error); $('remove-error').hidden = false; }
  finally {
    state.removeBusy = false;
    $('confirm-remove').disabled = $('cancel-remove').disabled = false;
    $('confirm-remove').textContent = '移除来源';
  }
};

$('menu').onclick = () => { document.body.classList.toggle('menu-open'); syncSidebar(); };
$('shortcuts').onclick = () => $('shortcuts-dialog').showModal();
$('close-shortcuts').onclick = () => $('shortcuts-dialog').close();
window.matchMedia('(max-width:720px)').addEventListener('change', syncSidebar);
document.querySelector('main').addEventListener('click', (event) => { if (!event.target.closest('#menu')) { document.body.classList.remove('menu-open'); syncSidebar(); } });
$('refresh').onclick = async () => { await albumEditor?.context(state.albumRoute, location.hash === '#settings', true); refreshStatus(true); };
$('sort').onchange = () => { state.sort = $('sort').value; state.offset = 0; refreshPhotos(); };
let debounce;
$('search').oninput = () => { clearTimeout(debounce); debounce = setTimeout(() => { state.query = $('search').value.trim(); state.offset = 0; refreshPhotos(); }, 300); };
$('previous').onclick = () => { state.offset = Math.max(0, state.offset - 60); refreshPhotos(); window.scrollTo({top: 0}); };
$('next').onclick = () => { if (state.next !== null) { state.offset = state.next; refreshPhotos(); window.scrollTo({top: 0}); } };
for (const id of ['grid','album-grid','album-direct-grid']) $(id).addEventListener('keydown', gridKeyboard);
$('original').onclick = () => setPhotoView(!state.originalView);
$('close').onclick = () => $('viewer').close();
$('viewer').addEventListener('close', () => {
  favoriteControl?.close(); photoEditor?.close(); albumEditor?.closePhoto();
  const managed = albumBrowser?.viewer || photoTimeline?.suspended;
  albumBrowser?.closeViewer(); photoTimeline?.closeViewer(); document.body.classList.remove('viewer-open');
  if (!managed && legacyReturn) { window.scrollTo({top:legacyReturn.scroll}); legacyReturn.focus?.focus({preventScroll:true}); }
  if (state.albumCoverDirty && state.albumRoute && !state.albumRoute.photos) { state.albumCoverDirty = false; albumBrowser.load(state.albumRoute,true); }
  if (state.favoriteDirty && state.favorites) { state.favoriteDirty = false; refreshPhotos(true); }
  else if (state.galleryDirty) refreshStatus();
});
$('photo-prev').onclick = () => stepPhoto(-1);
$('photo-next').onclick = () => stepPhoto(1);
function editableTarget(target) { return target?.isContentEditable || ['INPUT','TEXTAREA','SELECT'].includes(target?.tagName); }
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && photoEditor?.expanded) { event.preventDefault(); photoEditor.hide(true); return; }
  if (event.key === 'Escape' && albumEditor?.expanded && !$('viewer').open) { event.preventDefault(); albumEditor.hide(true); return; }
  if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing || editableTarget(event.target)) return;
  if (event.target?.closest?.('#photo-details,#album-details')) return;
  if ($('viewer').open) {
    if (event.key.toLowerCase() === 'i' && !event.repeat) { event.preventDefault(); photoEditor.toggle(); return; }
    if (state.originalView && ['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key)) {
      event.preventDefault();
      $('photo-container').scrollBy({left:({ArrowLeft:-120,ArrowRight:120}[event.key] || 0),top:({ArrowUp:-120,ArrowDown:120}[event.key] || 0)});
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); stepPhoto(event.key === 'ArrowLeft' ? -1 : 1); }
    if (event.key.toLowerCase() === 'f' && !event.repeat) { event.preventDefault(); favoriteControl.toggle(); }
    return;
  }
  if (document.querySelector('dialog[open]')) return;
  if (event.key.toLowerCase() === 'i' && albumEditor?.scope && !event.repeat) { event.preventDefault(); $('album-info-toggle').click(); return; }
  if (event.key === 'Escape') { document.body.classList.remove('menu-open'); syncSidebar(); $('menu').focus(); }
  else if (event.key === '/' && location.hash !== '#settings') { event.preventDefault(); if (state.albumRoute?.source && state.albumRoute.path !== null) { document.body.classList.add('album-filters-open'); $('album-browse-toggle').setAttribute('aria-expanded','true'); } (state.albumRoute && !state.albumRoute.photos ? $('album-search') : $('search')).focus(); }
  else if (event.key === '?') { event.preventDefault(); $('shortcuts-dialog').showModal(); }
});
let touchStart;
$('photo-container').addEventListener('touchstart', event => { const point = event.touches[0]; touchStart = !state.originalView && event.touches.length === 1 ? {x:point.clientX,y:point.clientY,time:Date.now()} : null; }, {passive:true});
$('photo-container').addEventListener('touchcancel', () => { touchStart = null; }, {passive:true});
$('photo-container').addEventListener('touchend', event => {
  if (touchStart && event.changedTouches.length === 1 && !event.touches.length) {
    const point = event.changedTouches[0], dx = point.clientX-touchStart.x, dy = point.clientY-touchStart.y;
    if (Math.abs(dx)>60 && Math.abs(dx)>Math.abs(dy)*1.5 && Date.now()-touchStart.time<1000) stepPhoto(dx>0?-1:1);
  }
  touchStart = null;
}, {passive:true});
photoTimeline = new LuzTimeline({
  grid: $('grid'), api,
  onResult(result) {
    state.items = result.items;
    state.total = result.total;
    if (state.albumRoute?.photos || state.favorites) $('total').textContent = result.total.toLocaleString();
    state.loadingPhotos = false;
    state.photosError = null;
    $('summary').textContent = (state.query ? '找到 ' : '共 ') + result.total.toLocaleString() + ' 张照片 · 按日期从新到旧';
    renderGalleryState();
  },
  onError(error) { state.loadingPhotos = false; state.photosError = error; renderGalleryState(); },
  onOpen(item, position, total) {
    state.items = [item]; state.offset = position; state.total = total; state.next = position + 1 < total ? position + 1 : null;
    showPhoto(0);
  },
});
albumBrowser = new LuzAlbums({
  onResult() { albumEditor?.renderFacts(); },
  api, observe: image => observer.observe(image), clearImages() { observer.disconnect(); imageQueue.length = 0; },
  onOpen(result, index) { state.items = result.items; state.offset = result.offset; state.total = result.total; state.next = result.next; showPhoto(index); },
  onError(error) {
    if (error.login) { const link = element('a', '登录 BuckyOS'); link.href = typeof error.login === 'string' ? error.login : '/login?redirect_url=' + encodeURIComponent(location.href); link.target = '_top'; $('album-message').append(link); }
  },
});
function applyFavorite(result) {
  for (const item of state.items) if (item.id === result.id) item.favorite = result.favorite;
  for (const page of photoTimeline?.cache.values() || []) for (const item of page.items) if (item.id === result.id) item.favorite = result.favorite;
  for (const item of albumBrowser?.preview?.items || []) if (item.id === result.id) item.favorite = result.favorite;
  for (const card of document.querySelectorAll('[data-photo-id="' + result.id + '"]')) card.dataset.favorite = String(result.favorite);
  const source = state.sources.find(item => item.id === result.source_id);
  if (source) source.favorite_total = result.source_favorite_total;
  state.favoritesRevision = result.favorites_revision;
  updateHeading();
  if (state.favorites) {
    if ($('viewer').open) { state.favoriteDirty = true; photoTimeline?.changed('收藏已更新，关闭照片后刷新'); }
    else { state.favoriteDirty = false; refreshPhotos(true); }
  }
}
for (const form of document.querySelectorAll('.details-form')) {
  form.addEventListener('focusin', event => {
    if (event.target.matches('textarea')) event.target.classList.add('is-editing');
  });
  form.addEventListener('focusout', event => {
    if (!form.contains(event.relatedTarget)) for (const field of form.querySelectorAll('textarea.is-editing')) field.classList.remove('is-editing');
  });
}
photoMaps = new LuzMaps({api,onError:detailsLogin});
photoEditor = new LuzPhotoEditor({api,onError:detailsLogin,maps:photoMaps});
favoriteControl = new LuzFavorites({api,button:$('favorite-photo'),message:$('favorite-message'),onChange:applyFavorite,
  onError(error) { if (error.login) { const link = element('a','登录 BuckyOS'); link.href = typeof error.login === 'string' ? error.login : '/login?redirect_url=' + encodeURIComponent(location.href); link.target='_top'; $('favorite-message').append(link); } }
});
function detailsLogin(error, node) {
  if (error.login) { const link = element('a','登录 BuckyOS'); link.href = typeof error.login === 'string' ? error.login : '/login?redirect_url=' + encodeURIComponent(location.href); link.target = '_top';node.append(link); }
}
albumEditor = new LuzAlbumEditor({api,onHeading:updateHeading,onError:detailsLogin,
  getFacts() {
    const route = state.albumRoute, source = currentSource(), parent = albumBrowser?.result?.parent;
    if (!route) return [];
    return [
      ['照片来源',source?.name], ['文件夹',route.path || '来源根目录'],
      ['照片数量', (route.photos ? state.total : parent?.photo_count ?? 0).toLocaleString() + ' 张'],
      ['浏览范围',route.photos === 'direct' ? '本目录照片' : route.photos ? '包括子相册' : '相册合集'],
      ['来源状态',source ? statusLabel(source) : '正在连接'],
      ['整理进度',source && metadataBusy(source) ? metadataSummary(source) : null],
      ['来源提示',source?.error], ['磁盘位置',source?.root]
    ];
  },
  onSaved(scope,result) {
    if (state.albumRoute?.source === scope.source && state.albumRoute.path === scope.path) {
      albumEditor.data = result; updateHeading();
      if (!state.albumRoute.photos) {
        if ($('viewer').open) state.albumCoverDirty = true;
        else albumBrowser.load(state.albumRoute,true);
      }
    }
    refreshStatus();
  }
});
$('place-settings').onclick = () => {$('viewer').close(); openSettings();};
renderPage();
refreshStatus(true);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshStatus(); });
setInterval(() => { if (!document.hidden && (state.sources.some(source => ['queued', 'scanning'].includes(source.state) || metadataBusy(source)) || Date.now() - lastStatusCheck >= 15000)) refreshStatus(); }, 3000);
