const AlbumRoutes = {
  parse(hash) {
    if (hash !== '#albums' && !hash.startsWith('#albums?')) return null;
    const params = new URLSearchParams(hash.split('?')[1] || '');
    return {source: params.get('source') || '', path: params.has('path') ? params.get('path') : null,
      mode: params.get('mode') === 'years' ? 'years' : 'events', query: params.get('q') || '',
      photos: ['all', 'direct'].includes(params.get('photos')) ? params.get('photos') : '',
      offset: Math.max(0, Math.min(10000000, Math.floor(Number(params.get('offset')) || 0)))};
  },
  url(route = {}) {
    const params = new URLSearchParams();
    if (route.source) params.set('source', route.source);
    if (route.path !== null && route.path !== undefined) params.set('path', route.path);
    if (route.mode === 'years') params.set('mode', route.mode);
    if (route.query) params.set('q', route.query);
    if (route.photos) params.set('photos', route.photos);
    if (route.offset) params.set('offset', String(route.offset));
    return '#albums' + (params.size ? '?' + params : '');
  },
  card(route, card) { return {...route, source: card.source_id, path: card.path, query: '', offset: 0, photos: card.kind === 'album' ? card.direct ? 'direct' : 'all' : ''}; },
};

class LuzAlbums {
  constructor({api, observe, clearImages, onOpen, onError}) {
    Object.assign(this, {api, observe, clearImages, onOpen, onError});
    this.generation = 0; this.positions = new Map(); this.returnRoute = '#albums';
    for (const mode of ['events', 'years']) document.getElementById('albums-' + mode).onclick = () => this.go({...this.route, mode, offset: 0});
    document.getElementById('album-search').oninput = event => {
      clearTimeout(this.searchTimer); const value = event.target.value;
      this.searchTimer = setTimeout(() => this.go({...this.route, query: value.trim(), offset: 0}), 300);
    };
    document.getElementById('album-previous').onclick = () => this.go({...this.route, offset: Math.max(0, this.route.offset - 60)});
    document.getElementById('album-next').onclick = () => { if (this.result?.next !== null) this.go({...this.route, offset: this.result.next}); };
    document.getElementById('album-reload').onclick = () => this.reload();
  }
  $(id) { return document.getElementById(id); }
  node(tag, text = '', className = '') { const node = document.createElement(tag); node.textContent = text; node.className = className; return node; }
  button(text, action, className = '') { const button = this.node('button', text, className); button.type = 'button'; button.onclick = action; return button; }
  go(route) { location.hash = AlbumRoutes.url(route); }
  reload() {
    this.revision = '';
    const route = {...this.route, offset: 0};
    if (location.hash !== AlbumRoutes.url(route)) this.go(route);
    else return this.load(route, true);
  }
  showError(error, route = this.route, retry = () => this.reload()) {
    this.route = route;
    this.$('album-message').replaceChildren(this.node('p', error.message), this.button('重新加载相册', retry, 'primary'));
    this.$('album-message').hidden = false;
    if (error.login) this.onError(error);
  }
  leave() {
    clearTimeout(this.searchTimer);
    if (this.active && this.key) { this.positions.set(this.key, window.scrollY); if (this.positions.size > 20) this.positions.delete(this.positions.keys().next().value); }
    this.active = false; this.generation++; this.controller?.abort();
  }
  changed() { if (this.result) this.$('album-update').hidden = false; }
  async load(route, refresh = false) {
    if (!route || route.photos) return;
    const oldKey = this.key, entering = !this.active;
    if (oldKey !== AlbumRoutes.url(route)) this.leave();
    else this.controller?.abort();
    this.active = true; this.route = {...route}; this.key = AlbumRoutes.url(route);
    const generation = ++this.generation;
    if (oldKey !== this.key) {
      this.result = null; this.clearImages(); this.$('album-grid').replaceChildren();
      this.$('album-direct').hidden = true; this.$('album-pagination').hidden = true;
      this.$('album-breadcrumb').replaceChildren(); this.$('collection-actions').replaceChildren();
      this.$('album-heading').textContent = '相册'; this.$('album-summary').textContent = '';
    }
    this.controller = new AbortController();
    this.$('album-search').value = route.query;
    for (const mode of ['events', 'years']) this.$('albums-' + mode).setAttribute('aria-pressed', String(route.mode === mode));
    this.$('album-message').hidden = false; this.$('album-message').textContent = '正在整理这些回忆…';
    this.$('album-page').setAttribute('aria-busy', 'true');
    this.$('album-previous').disabled = this.$('album-next').disabled = true;
    const params = new URLSearchParams({source: route.source, mode: route.mode, q: route.query, offset: route.offset});
    if (route.path !== null) params.set('parent', route.path);
    const scopeKey = AlbumRoutes.url({...route, offset: 0});
    if (!refresh && route.offset && this.scopeKey === scopeKey && this.revision) params.set('revision', this.revision);
    try {
      const result = await this.api('albums?' + params, undefined, this.controller.signal);
      if (generation !== this.generation) return;
      this.result = result; this.revision = result.revision; this.scopeKey = scopeKey;
      this.render(result);
      if (result.parent?.direct_count && !route.query) await this.directPhotos(generation);
      if (generation === this.generation && (entering || oldKey !== this.key)) window.scrollTo({top: this.positions.get(this.key) || 0});
    } catch (error) {
      if (generation !== this.generation || error.name === 'AbortError') return;
      this.showError(error);
    } finally { if (generation === this.generation) this.$('album-page').removeAttribute('aria-busy'); }
  }
  render(result) {
    const parent = result.parent;
    this.$('album-page').dataset.detail = String(!!parent);
    this.$('album-update').hidden = true;
    this.$('album-heading').textContent = parent?.name || '相册';
    this.$('album-summary').textContent = this.route.query ? '找到 ' + result.total.toLocaleString() + ' 个相册与合集' : parent ?
      (parent.kind === 'year' ? '年份合集' : '相册合集') + ' · 共 ' + parent.photo_count.toLocaleString() + ' 张照片' :
      result.total.toLocaleString() + ' 个相册与合集 · ' + (this.route.mode === 'events' ? '按日期倒序，展开年份目录' : '保留年份目录，按日期倒序');
    if (result.partial) this.$('album-summary').textContent += ' · 后台仍在整理，内容会逐步补齐';
    this.$('collection-description').textContent = parent?.description || '';
    this.$('collection-warning').textContent = parent?.metadata_error || (parent?.cover_missing ? '指定封面暂不可用，当前使用自动封面。' : '');
    this.$('album-breadcrumb').replaceChildren();
    if (parent) {
      this.$('album-breadcrumb').append(this.button('相册', () => this.go({source: this.route.source, mode: this.route.mode})));
      for (const crumb of result.breadcrumbs) this.$('album-breadcrumb').append(document.createTextNode(' / '), this.button(crumb.name, () => this.go({...this.route, path: crumb.path, query: '', offset: 0})));
    }
    this.$('collection-actions').replaceChildren();
    if (parent?.photo_count) this.$('collection-actions').append(this.button('查看全部 ' + parent.photo_count.toLocaleString() + ' 张照片', () => this.openPhotos(false), 'primary'));
    this.clearImages(); this.$('album-grid').replaceChildren(); this.$('album-direct-grid').replaceChildren();
    this.$('album-direct').hidden = true;
    for (const item of result.items) {
      const card = this.button('', () => { this.returnRoute = this.key; this.go(AlbumRoutes.card(this.route, item)); }, 'album-card');
      card.setAttribute('aria-label', (item.kind === 'year' ? '年份合集' : item.kind === 'collection' ? '合集' : '相册') + '：' + item.name);
      const cover = this.node('div', '', 'album-cover' + (item.kind !== 'album' && item.covers.length > 1 ? ' album-mosaic' : ''));
      cover.append(this.node('span', '正在读取封面', 'album-cover-placeholder'));
      for (const id of item.covers.slice(0, item.kind === 'album' ? 1 : 3)) {
        const img = document.createElement('img'); img.alt = ''; img.decoding = 'async'; img.dataset.src = '/photo-album/thumb/' + id;
        cover.append(img); this.observe(img);
      }
      if (item.kind !== 'album') cover.append(this.node('b', item.kind === 'year' ? item.year + ' · 年份合集' : '▱ 相册合集', 'album-badge'));
      card.append(cover, this.node('h2', item.name), this.node('p', item.photo_count.toLocaleString() + ' 张照片' + (item.kind !== 'album' ? ' · ' + item.child_count + ' 个子项' : '')),
        this.node('small', item.source_name + (item.source_state === 'offline' ? ' · 来源离线' : '') + (item.date ? ' · ' + item.date : '')));
      if (item.description) card.append(this.node('p', item.description, 'album-card-description'));
      if (item.metadata_error || item.cover_missing) card.append(this.node('small', item.metadata_error ? '相册元数据需要检查' : '指定封面暂不可用', 'album-card-warning'));
      this.$('album-grid').append(card);
    }
    this.$('album-message').hidden = result.items.length > 0 || (!!parent?.direct_count && !this.route.query);
    if (!this.$('album-message').hidden) {
      this.$('album-message').replaceChildren(this.node('h2', this.route.query ? '没有找到这个相册' : '还没有收录相册'),
        this.node('p', this.route.query ? '换一个相册或合集名称试试。' : '有照片的目录会出现在这里。扫描中的内容会陆续补齐。'));
      if (this.route.query) this.$('album-message').append(this.button('清除搜索', () => this.go({...this.route, query: '', offset: 0})));
      else this.$('album-message').append(this.button('管理照片来源', () => { location.hash = 'settings'; }));
    }
    this.$('album-pagination').hidden = result.total <= 60;
    this.$('album-previous').disabled = result.offset === 0; this.$('album-next').disabled = result.next === null;
    this.$('album-page-info').textContent = (result.offset + 1) + '–' + (result.offset + result.items.length) + ' / ' + result.total;
  }
  openPhotos(direct) { this.returnRoute = this.key; this.go({...this.route, photos: direct ? 'direct' : 'all', offset: 0, query: ''}); }
  async directPhotos(generation) {
    this.$('album-direct').hidden = false;
    this.$('album-direct-title').textContent = '本目录照片 · ' + this.result.parent.direct_count.toLocaleString() + ' 张';
    this.$('album-direct-actions').replaceChildren(this.button('查看全部本目录照片', () => this.openPhotos(true)));
    this.$('album-direct-grid').textContent = '正在读取照片…';
    try {
      const result = await this.api('photos?' + new URLSearchParams({source: this.route.source, album: this.route.path, direct: '1', sort: 'timeline', offset: '0'}), undefined, this.controller.signal);
      if (generation !== this.generation) return;
      this.preview = result; this.$('album-direct-grid').replaceChildren();
      for (const [index, item] of result.items.slice(0, 12).entries()) {
        const card = this.button('', () => this.openViewer(result, index), 'album-direct-photo');
        card.dataset.photoId = item.id; card.dataset.favorite = String(!!item.favorite); card.setAttribute('aria-label', '查看 ' + item.name);
        const img = document.createElement('img'); img.alt = ''; img.decoding = 'async'; img.dataset.src = '/photo-album/thumb/' + item.id;
        card.append(this.node('span', '正在读取预览'), img); this.$('album-direct-grid').append(card); this.observe(img);
      }
    } catch (error) {
      if (generation === this.generation && error.name !== 'AbortError') {
        this.$('album-direct-grid').replaceChildren(this.node('p', error.message), this.button('重试', () => this.directPhotos(generation)));
        if (error.login) this.showError(error);
      }
    }
  }
  openViewer(result, index) {
    if (!this.viewer) { this.returnScroll = window.scrollY; this.returnId = result.items[index].id; }
    this.viewer = {result, index}; document.body.classList.add('viewer-open'); this.onOpen(result, index);
  }
  async step(direction) {
    if (!this.viewer || this.viewerBusy) return;
    const {result, index} = this.viewer, position = result.offset + index + direction;
    if (position < 0 || position >= result.total) return;
    if (index + direction >= 0 && index + direction < result.items.length) return this.openViewer(result, index + direction);
    this.viewerBusy = true; const viewer = this.viewer, generation = this.generation;
    try {
      const next = await this.api('photos?' + new URLSearchParams({source: this.route.source, album: this.route.path, direct: '1', sort: 'timeline', offset: Math.floor(position / 60) * 60, revision: result.revision}));
      if (this.viewer !== viewer || generation !== this.generation) return;
      this.openViewer(next, position % 60);
    } catch (error) { if (this.viewer === viewer) { this.$('photo-position').textContent = error.message; if (error.status === 409) this.changed(); } }
    finally { this.viewerBusy = false; }
  }
  closeViewer() {
    if (!this.viewer) return;
    this.viewer = null; document.body.classList.remove('viewer-open'); window.scrollTo({top: this.returnScroll});
    this.$('album-direct-grid').querySelector('[data-photo-id="' + this.returnId + '"]')?.focus({preventScroll: true});
  }
}
if (typeof module !== 'undefined') module.exports = {AlbumRoutes, LuzAlbums};
