const $ = (id) => document.getElementById(id);
const service = '/photo-album/';
const state = {album: '', query: '', sort: 'name', offset: 0, next: null, total: 0, items: [], selected: 0, request: 0, ready: false};
let activeImages = 0;
const imageQueue = [];
const observer = new IntersectionObserver((entries) => {
  for (const entry of entries) if (entry.isIntersecting) {
    observer.unobserve(entry.target);
    imageQueue.push(entry.target);
  }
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
      if (failed) { if (label) label.textContent = '预览不可用 · 点击查看'; }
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
    .then((response) => response.ok)
    .catch(() => false)
    .finally(() => { sessionRefresh = undefined; });
  return sessionRefresh;
}

async function api(path) {
  const request = () => fetch(`${service}api/${path}`, {credentials: 'same-origin', cache: 'no-store'});
  let response = await request();
  if (response.status === 401 && await refreshSession()) response = await request();
  if (response.status === 401) {
    const data = await response.json();
    const error = new Error('请使用相册所有者的 BuckyOS 账号登录。');
    error.login = data.login_url || true;
    throw error;
  }
  if (!response.ok) throw new Error('相册暂时无法连接，请稍后刷新。');
  return response.json();
}

function message(text, login = false) {
  $('message').hidden = !text;
  $('message').replaceChildren();
  if (!text) return;
  const p = document.createElement('div');
  p.textContent = text;
  $('message').append(p);
  if (login) {
    const link = document.createElement('a');
    const url = new URL('/login', location.origin);
    url.searchParams.set('redirect_url', location.href);
    link.href = typeof login === 'string' ? login : url.href;
    link.target = '_top';
    link.textContent = '登录 BuckyOS';
    $('message').append(link);
  }
}

function button(text, onClick) {
  const element = document.createElement('button');
  element.textContent = text;
  element.onclick = onClick;
  return element;
}

async function selectAlbum(path) {
  state.album = path;
  state.offset = 0;
  document.body.classList.remove('menu-open');
  $('heading').textContent = path ? path.split('/').at(-1) : '那些值得留住的时光';
  $('all').classList.toggle('selected', !path);
  for (const item of $('albums').children) item.classList.toggle('selected', item.dataset.path === path);
  $('breadcrumb').replaceChildren();
  if (path) {
    $('breadcrumb').append(button('全部照片', () => selectAlbum('')));
    const parts = path.split('/');
    parts.forEach((name, index) => {
      $('breadcrumb').append(document.createTextNode(' / '), button(name, () => selectAlbum(parts.slice(0, index + 1).join('/'))));
    });
  }
  await refreshPhotos();
  try {
    const albums = await api(`albums?parent=${encodeURIComponent(path)}`);
    if (state.album !== path) return;
    $('subalbums').replaceChildren();
    if (path) for (const item of albums.items) $('subalbums').append(button('▱ ' + item.name, () => selectAlbum(item.path)));
  } catch {}
}

async function refreshPhotos() {
  const request = ++state.request;
  $('previous').disabled = $('next').disabled = true;
  $('grid').setAttribute('aria-busy', 'true');
  const params = new URLSearchParams({album: state.album, q: state.query, sort: state.sort, offset: String(state.offset)});
  try {
    const result = await api(`photos?${params}`);
    if (request !== state.request) return;
    state.items = result.items;
    state.total = result.total;
    state.next = result.next;
    observer.disconnect();
    imageQueue.length = 0;
    $('grid').replaceChildren();
    for (const [index, item] of result.items.entries()) {
      const card = button('', () => showPhoto(index));
      card.className = 'photo-card';
      card.setAttribute('aria-label', `查看 ${item.name}`);
      const picture = document.createElement('div');
      picture.className = 'photo-image';
      const placeholder = document.createElement('span');
      placeholder.textContent = '正在生成预览';
      const img = document.createElement('img');
      img.alt = item.name;
      img.dataset.src = `${service}thumb/${item.id}`;
      img.decoding = 'async';
      picture.append(placeholder, img);
      const title = document.createElement('span');
      title.className = 'photo-title';
      title.textContent = item.name;
      const folder = document.createElement('span');
      folder.className = 'photo-folder';
      folder.textContent = item.folder || '照片库根目录';
      card.append(picture, title, folder);
      $('grid').append(card);
      observer.observe(img);
    }
    message(result.items.length ? '' : state.query ? '没有找到匹配的照片，试试其他文件名或文件夹名。' : '此处暂无已索引的照片。首次扫描期间，照片会陆续出现。');
    $('summary').textContent = state.query ? `找到 ${result.total.toLocaleString()} 张匹配的照片` : state.album ? `这个文件夹及子文件夹共有 ${result.total.toLocaleString()} 张照片` : '走进熟悉的画面，重温每一段记忆。';
    $('previous').disabled = state.offset === 0;
    $('next').disabled = result.next === null;
    $('page-info').textContent = result.total ? `${state.offset + 1}–${state.offset + result.items.length} / ${result.total.toLocaleString()} 张` : '0 张照片';
  } catch (error) { if (request === state.request) message(error.message, error.login); }
  finally { if (request === state.request) $('grid').removeAttribute('aria-busy'); }
}

function showPhoto(index) {
  if (!state.items.length) return;
  state.selected = Math.max(0, Math.min(index, state.items.length - 1));
  const item = state.items[state.selected];
  $('photo-name').textContent = item.name;
  const modified = new Date(item.mtime / 1e6).toLocaleDateString('zh-CN');
  $('photo-detail').textContent = `${item.folder || '照片库'} · ${(item.size / 1024 / 1024).toFixed(1)} MB · 文件修改于 ${modified}`;
  $('original').href = `${service}original/${item.id}`;
  $('photo-loading').textContent = '正在读取照片…';
  $('photo-loading').hidden = false;
  $('photo').hidden = true;
  $('photo').onload = () => { $('photo').hidden = false; $('photo-loading').hidden = true; };
  $('photo').onerror = () => { $('photo-loading').textContent = '这张照片暂时无法预览，可以打开原图。'; };
  $('photo').alt = item.name;
  $('photo').src = `${service}preview/${item.id}`;
  $('photo-position').textContent = `${state.offset + state.selected + 1} / ${state.total.toLocaleString()}`;
  $('photo-prev').disabled = state.selected === 0 && state.offset === 0;
  $('photo-next').disabled = state.selected === state.items.length - 1 && state.next === null;
  if (!$('viewer').open) $('viewer').showModal();
}

async function stepPhoto(direction) {
  const index = state.selected + direction;
  if (index >= 0 && index < state.items.length) return showPhoto(index);
  if (direction > 0 && state.next !== null) {
    state.offset = state.next;
    await refreshPhotos();
    showPhoto(0);
  } else if (direction < 0 && state.offset > 0) {
    state.offset = Math.max(0, state.offset - 60);
    await refreshPhotos();
    showPhoto(state.items.length - 1);
  }
}

async function refreshStatus(initial = false) {
  try {
    const status = await api('status');
    $('total').textContent = status.total.toLocaleString();
    $('sidebar-count').textContent = status.total.toLocaleString();
    $('connection').textContent = status.scanning ? `索引中 · 已发现 ${status.scanned.toLocaleString()} 张` : status.errors ? `部分目录暂不可读 · ${status.errors} 项` : '照片库已连接';
    $('source').textContent = `照片来源：${status.root} · 原文件只读 · 索引每 30 分钟自动更新`;
    if (initial || !state.ready || status.scanning) {
      const albums = await api('albums');
      $('albums').replaceChildren();
      for (const item of albums.items) {
        const element = button(item.name, () => selectAlbum(item.path));
        element.dataset.path = item.path;
        element.classList.toggle('selected', item.path === state.album);
        $('albums').append(element);
      }
    }
    if (!state.ready || (status.total > 0 && state.items.length === 0 && !state.query && !state.album)) await refreshPhotos();
    state.ready = true;
  } catch (error) {
    $('connection').textContent = error.login ? '需要登录' : '连接暂不可用';
    $('summary').textContent = '你的照片保留在自己的电脑上。';
    message(error.message, error.login);
  }
}

$('all').onclick = () => selectAlbum('');
$('menu').onclick = () => document.body.classList.toggle('menu-open');
document.querySelector('main').addEventListener('click', (event) => { if (!event.target.closest('#menu')) document.body.classList.remove('menu-open'); });
$('refresh').onclick = async () => { await refreshStatus(true); await refreshPhotos(); };
$('sort').onchange = () => { state.sort = $('sort').value; state.offset = 0; refreshPhotos(); };
let debounce;
$('search').oninput = () => { clearTimeout(debounce); debounce = setTimeout(() => { state.query = $('search').value.trim(); state.offset = 0; refreshPhotos(); }, 300); };
$('previous').onclick = () => { state.offset = Math.max(0, state.offset - 60); refreshPhotos(); window.scrollTo({top: 0}); };
$('next').onclick = () => { if (state.next !== null) { state.offset = state.next; refreshPhotos(); window.scrollTo({top: 0}); } };
$('close').onclick = () => $('viewer').close();
$('photo-prev').onclick = () => stepPhoto(-1);
$('photo-next').onclick = () => stepPhoto(1);
document.addEventListener('keydown', (event) => { if ($('viewer').open && (event.key === 'ArrowLeft' || event.key === 'ArrowRight')) { event.preventDefault(); stepPhoto(event.key === 'ArrowLeft' ? -1 : 1); } });
let touchStart;
$('photo-container').addEventListener('touchstart', (event) => { touchStart = event.touches.length === 1 ? event.touches[0].clientX : null; }, {passive: true});
$('photo-container').addEventListener('touchend', (event) => { if (touchStart !== null && event.changedTouches.length === 1) { const delta = event.changedTouches[0].clientX - touchStart; if (Math.abs(delta) > 60) stepPhoto(delta > 0 ? -1 : 1); } touchStart = null; }, {passive: true});
refreshStatus(true);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshStatus(); });
setInterval(() => { if (!document.hidden) refreshStatus(); }, 15000);
