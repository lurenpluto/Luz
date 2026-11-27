const TimelineLayout = (() => {
  const pageSize = 60;
  function layout(items, width, previousDate = null) {
    const gap = width < 600 ? 4 : 6, target = width < 600 ? 128 : 184;
    const rows = [];
    let y = 0, start = 0, previous = previousDate;
    while (start < items.length) {
      const date = items[start].photo_date;
      let end = start + 1;
      while (end < items.length && items[end].photo_date === date) end++;
      if (date !== previous) { rows.push({type: 'date', date, top: y, height: 48}); y += 48; }
      let first = start;
      while (first < end) {
        let last = first, sum = 0;
        while (last < end) {
          sum += ratio(items[last]); last++;
          if (sum * target + (last - first - 1) * gap >= width) break;
        }
        const available = width - (last - first - 1) * gap;
        const height = Math.min(target, available / sum);
        let left = 0;
        const cells = [];
        for (let i = first; i < last; i++) {
          const cellWidth = ratio(items[i]) * height;
          cells.push({index: i, left, width: cellWidth}); left += cellWidth + gap;
        }
        rows.push({type: 'photos', date, top: y, height, cells});
        y += height + gap; first = last;
      }
      previous = date; start = end;
    }
    return {rows, height: Math.max(1, y)};
  }
  function ratio(item) { return Math.max(.1, Math.min(10, Number(item.aspect_ratio) || 1.33)); }
  function positions(heights) {
    const result = [0];
    for (const height of heights) result.push(result.at(-1) + height);
    return result;
  }
  function pageAt(positions, y) {
    let low = 0, high = Math.max(0, positions.length - 2);
    while (low < high) { const mid = Math.ceil((low + high) / 2); if (positions[mid] <= y) low = mid; else high = mid - 1; }
    return low;
  }
  function months(items) {
    let offset = 0;
    return items.map(item => { const result = {...item, offset}; offset += item.count; return result; });
  }
  return {pageSize, layout, positions, pageAt, months};
})();

class LuzTimeline {
  constructor({grid, api, onResult, onError, onOpen}) {
    Object.assign(this, {grid, api, onResult, onError, onOpen});
    this.active = false; this.focusIndex = 0; this.focusRequest = 0; this.generation = 0; this.cache = new Map(); this.mounted = new Map(); this.flights = new Map();
    this.imageQueue = []; this.images = new Set(); this.visible = true; this.suspended = false;
    this.imageObserver = new IntersectionObserver(entries => {
      for (const entry of entries) if (entry.isIntersecting) { this.imageObserver.unobserve(entry.target); this.imageQueue.push(entry.target); }
      this.loadImages();
    }, {rootMargin: '300px'});
    this.schedule = () => {
      if (this.frame) return;
      this.frame = requestAnimationFrame(() => { this.frame = 0; this.render(); });
    };
    window.addEventListener('scroll', this.schedule, {passive: true});
    this.resize = new ResizeObserver(() => this.reflow()); this.resize.observe(grid);
    document.getElementById('apply-timeline-update').onclick = () => this.start(this.scope, true);
    document.getElementById('month-jump').onclick = () => document.getElementById('month-dialog').showModal();
    grid.addEventListener('keydown', event => {
      const card = event.target.closest('.timeline-photo');
      if (card && ['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key) && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey) { event.preventDefault(); this.navigateFocus(Number(card.dataset.index), event.key); }
    });
    document.getElementById('close-month').onclick = () => document.getElementById('month-dialog').close();
  }
  node(tag, text = '', className = '') {
    const node = document.createElement(tag); node.textContent = text; node.className = className; return node;
  }
  dispose(page) {
    const node = this.mounted.get(page);
    if (!node) return;
    for (const img of node.querySelectorAll('img')) {
      this.imageObserver.unobserve(img); this.images.delete(img); img.onload = img.onerror = null; img.removeAttribute('src');
    }
    node.remove(); this.mounted.delete(page);
    this.imageQueue = this.imageQueue.filter(img => img.isConnected);
  }
  stop() {
    this.active = false; this.generation++; this.controller?.abort();
    for (const page of this.mounted.keys()) this.dispose(page);
    this.cache.clear(); this.flights.clear(); this.imageQueue.length = 0;
    this.grid.style.height = ''; this.grid.classList.remove('timeline-grid');
    document.body.classList.remove('has-timeline');
    for (const id of ['timeline-rail', 'month-jump', 'timeline-update']) document.getElementById(id).hidden = true;
  }
  async start(scope, preserve = false) {
    const anchor = preserve && this.active && this.visible ? this.anchor() : null;
    this.stop(); this.active = true; this.scope = {...scope}; this.controller = new AbortController();
    const generation = this.generation; this.stale = false; this.failed = new Set(); this.revision = ''; this.calendar = []; this.currentMonth = ''; this.viewerIndex = null;
    this.total = 0; this.heights = []; this.positions = [0]; this.width = Math.max(160, this.grid.clientWidth);
    this.grid.replaceChildren(); this.grid.classList.add('timeline-grid'); document.body.classList.add('has-timeline');
    this.width = Math.max(160, this.grid.clientWidth);
    if (!anchor && this.visible) window.scrollTo({top: 0});
    const params = new URLSearchParams({...scope, sort: 'timeline', offset: '0'});
    if (anchor) params.set('anchor', anchor.id);
    const calendarPromise = this.api('timeline?' + new URLSearchParams(scope), undefined, this.controller.signal).catch(error => ({error}));
    try {
      let result = await this.api('photos?' + params, undefined, this.controller.signal);
      if (generation !== this.generation) return;
      const fallbackIndex = anchor && result.anchor_offset === null && result.total ? Math.min(anchor.index, result.total-1) : null;
      if (fallbackIndex !== null && Math.floor(fallbackIndex/60)*60 !== result.offset) {
        result = await this.api('photos?' + new URLSearchParams({...scope,sort:'timeline',offset:Math.floor(fallbackIndex/60)*60,revision:result.revision}),undefined,this.controller.signal);
        if (generation !== this.generation) return;
      }
      this.focusIndex = anchor ? result.anchor_offset ?? fallbackIndex ?? 0 : 0;
      this.total = result.total; this.revision = result.revision;
      const estimate = Math.ceil(60 / Math.max(1, this.width / (this.width < 600 ? 170 : 245))) * (this.width < 600 ? 138 : 202);
      this.heights = Array(Math.ceil(this.total / 60)).fill(estimate);
      this.positions = TimelineLayout.positions(this.heights);
      const page = Math.floor(result.offset / 60);
      this.put(page, result, false);
      this.onResult(result);
      if (anchor && result.anchor_offset !== null) this.scrollToIndex(result.anchor_offset, anchor.delta);
      else if (fallbackIndex !== null) this.scrollToIndex(fallbackIndex, anchor.delta);
      else this.schedule();
      const calendar = await calendarPromise;
      if (generation !== this.generation) return;
      if (calendar.error) { this.changed('年月导航暂不可用，请重试'); return; }
      this.calendar = TimelineLayout.months(calendar.items); this.calendarRevision = calendar.revision;
      this.renderCalendar();
      if (calendar.revision !== this.revision) this.changed();
    } catch (error) { if (generation === this.generation && error.name !== 'AbortError') this.onError(error); }
  }
  top() { return this.grid.getBoundingClientRect().top + window.scrollY; }
  anchor() {
    const y = Math.max(0, window.scrollY - this.top());
    const first = TimelineLayout.pageAt(this.positions, y);
    const candidates = [];
    for (const page of [first, first + 1]) {
      const data = this.cache.get(page);
      for (const row of data?.layout.rows || []) if (row.type === 'photos' && this.positions[page] + row.top + row.height > y) candidates.push({page, data, row});
    }
    const chosen = candidates.find(({page, row}) => this.positions[page] + row.top >= y) || candidates[0];
    if (!chosen) return null;
    const {page, data, row} = chosen;
    return {id: data.items[row.cells[0].index].id, index: page * 60 + row.cells[0].index,
      delta: this.top() + this.positions[page] + row.top - window.scrollY};
  }

  put(page, result, preserve = true) {
    const currentPage = TimelineLayout.pageAt(this.positions, Math.max(0, window.scrollY - this.top()));
    const oldTop = this.positions[currentPage] || 0;
    result.layout = TimelineLayout.layout(result.items, this.width, result.previous_date);
    this.recentPage = page;
    this.cache.delete(page); this.cache.set(page, result); this.heights[page] = result.layout.height;
    this.positions = TimelineLayout.positions(this.heights); this.grid.style.height = this.positions.at(-1) + 'px';
    this.dispose(page);
    if (preserve && page < currentPage && !this.suspended) window.scrollBy(0, this.positions[currentPage] - oldTop);
    this.trim(); this.schedule();
  }
  trim() {
    const center = TimelineLayout.pageAt(this.positions, Math.max(0, window.scrollY - this.top()));
    while (this.cache.size > 12) {
      const candidates = [...this.cache.keys()].filter(page => !this.mounted.has(page) && page !== this.recentPage && page !== Math.floor((this.viewerIndex ?? -60) / 60));
      if (!candidates.length) break;
      candidates.sort((a, b) => Math.abs(b - center) - Math.abs(a - center)); this.cache.delete(candidates[0]);
    }
  }
  async get(page) {
    if (page < 0 || page >= this.heights.length) return null;
    if (this.cache.has(page)) return this.cache.get(page);
    if (this.stale) return null;
    if (this.flights.has(page)) return this.flights.get(page);
    const generation = this.generation;
    const promise = (async () => {
      try {
        const params = new URLSearchParams({...this.scope, sort: 'timeline', offset: page * 60, revision: this.revision});
        const result = await this.api('photos?' + params, undefined, this.controller.signal);
        if (generation !== this.generation) return null;
        this.failed.delete(page); this.put(page, result); return result;
      } catch (error) {
        if (generation !== this.generation || error.name === 'AbortError') return null;
        if (error.status === 409) this.changed();
        else { this.failed.add(page); if (error.login) this.onError(error); }
        this.dispose(page); return null;
      } finally {
        if (generation === this.generation) { this.flights.delete(page); this.schedule(); }
      }
    })();
    this.flights.set(page, promise); return promise;
  }
  changed(text = '照片日期或内容已更新') {
    const oldTop = this.top();
    this.stale = true;
    for (const page of this.mounted.keys()) if (!this.cache.has(page)) this.dispose(page);
    const banner = document.getElementById('timeline-update'); banner.hidden = false; banner.querySelector('span').textContent = text;
    if (!this.suspended && window.scrollY > oldTop) window.scrollBy(0, this.top() - oldTop);
    this.schedule();
  }
  visibility(visible) {
    this.visible = visible;
    document.getElementById('timeline-rail').hidden = !visible || !this.active || !this.calendar?.length;
    document.getElementById('month-jump').hidden = !visible || !this.active || !this.calendar?.length;
    if (visible) this.schedule();
  }
  render() {
    if (!this.active || !this.visible || this.suspended || !this.total) return;
    const y = Math.max(0, window.scrollY - this.top());
    const first = TimelineLayout.pageAt(this.positions, Math.max(0, y - 600));
    const last = Math.min(first + 5, TimelineLayout.pageAt(this.positions, y + window.innerHeight + 600));
    for (const page of this.mounted.keys()) if (page < first || page > last) this.dispose(page);
    for (let page = first; page <= last; page++) {
      const data = this.cache.get(page);
      let node = this.mounted.get(page);
      if (!node) {
        node = this.node('div', '', 'timeline-page'); node.dataset.page = page;
        if (data) this.paint(node, data, page);
        else {
          const retry = this.failed.has(page), text = this.stale ? '日期已更新，更新后继续浏览' : retry ? '加载失败，点击重试' : '正在拾取这段时光…';
          const action = this.node('button', text, 'timeline-placeholder');
          action.onclick = () => { if (this.stale) this.start(this.scope, true); else { this.failed.delete(page); this.get(page); this.dispose(page); this.schedule(); } };
          action.disabled = !retry && !this.stale; node.append(action);
        }
        this.grid.append(node); this.mounted.set(page, node);
      }
      node.style.top = this.positions[page] + 'px'; node.style.height = this.heights[page] + 'px';
      if (!data && !this.stale && !this.failed.has(page) && this.flights.size < 2) this.get(page);
    }
    const current = this.cache.get(TimelineLayout.pageAt(this.positions, y));
    if (current) {
      const page = Math.floor(current.offset / 60);
      const row = current.layout.rows.find(row => this.positions[page] + row.top + row.height > y + 80);
      this.highlightMonth((row?.date || current.items[0]?.photo_date || '').slice(0, 7));
    }
    const cards = [...this.grid.querySelectorAll('.timeline-photo')];
    if (cards.length && !cards.some(card => Number(card.dataset.index) === this.focusIndex)) this.focusIndex = Number(cards[0].dataset.index);
    for (const card of cards) card.tabIndex = Number(card.dataset.index) === this.focusIndex ? 0 : -1;
    this.trim(); this.loadImages();
    this.grid.dataset.cachedPhotos = [...this.cache.values()].reduce((sum, page) => sum + page.items.length, 0);
  }
  paint(node, data, page) {
    for (const row of data.layout.rows) {
      if (row.type === 'date') {
        const date = new Date(row.date + 'T12:00:00');
        const heading = this.node('h2', date.toLocaleDateString('zh-CN', {year: 'numeric', month: 'long', day: 'numeric', weekday: 'long'}), 'timeline-day');
        heading.style.top = row.top + 'px'; node.append(heading); continue;
      }
      for (const cell of row.cells) {
        const item = data.items[cell.index], card = this.node('button', '', 'timeline-photo');
        card.dataset.photoId = item.id; card.dataset.favorite = String(!!item.favorite); card.dataset.index = page * 60 + cell.index;
        card.setAttribute('aria-label', item.photo_date + ' · ' + item.name);
        card.tabIndex = page*60+cell.index === this.focusIndex ? 0 : -1;
        card.onfocus = () => { this.focusIndex = Number(card.dataset.index); for (const other of this.grid.querySelectorAll('.timeline-photo')) other.tabIndex = other === card ? 0 : -1; };
        card.title = item.name + ' · ' + item.photo_date;
        Object.assign(card.style, {top: row.top + 'px', left: cell.left + 'px', width: cell.width + 'px', height: row.height + 'px'});
        const image = document.createElement('img'); image.alt = ''; image.decoding = 'async'; image.dataset.src = '/photo-album/thumb/' + item.id;
        card.append(this.node('span', '正在读取预览'), image); card.onclick = () => this.open(page * 60 + cell.index);
        node.append(card); this.imageObserver.observe(image);
      }
    }
  }
  async navigateFocus(index, key) {
    const request = ++this.focusRequest, generation = this.generation;
    let target = index + (key === 'ArrowLeft' ? -1 : key === 'ArrowRight' ? 1 : 0);
    if (key === 'ArrowUp' || key === 'ArrowDown') {
      let page = Math.floor(index/60), data = await this.get(page);
      if (!data) return;
      let rows = data.layout.rows.filter(row => row.type === 'photos');
      const rowIndex = rows.findIndex(row => row.cells.some(cell => cell.index === index%60));
      const cell = rows[rowIndex]?.cells.find(cell => cell.index === index%60);
      if (!cell) return;
      const direction = key === 'ArrowUp' ? -1 : 1, center = cell.left + cell.width/2;
      let row = rows[rowIndex + direction];
      if (!row) {
        page += direction; data = await this.get(page); if (!data) return;
        rows = data.layout.rows.filter(row => row.type === 'photos'); row = direction < 0 ? rows.at(-1) : rows[0];
      }
      if (!row) return;
      const nearest = row.cells.reduce((a,b) => Math.abs(a.left+a.width/2-center) <= Math.abs(b.left+b.width/2-center) ? a : b);
      target = page*60 + nearest.index;
    }
    if (target < 0 || target >= this.total) return;
    const data = await this.get(Math.floor(target/60));
    if (!data || generation !== this.generation || request !== this.focusRequest || !this.visible) return;
    this.focusIndex = target; this.scrollToIndex(target, Math.min(180, window.innerHeight/3)); this.render();
    this.grid.querySelector('[data-index="' + target + '"]')?.focus({preventScroll:true});
  }
  loadImages() {
    while (this.images.size < 4 && this.imageQueue.length) {
      const image = this.imageQueue.shift(); if (!image.isConnected) continue;
      this.images.add(image);
      const done = failed => {
        image.onload = image.onerror = null; this.images.delete(image);
        if (image.isConnected) { image.parentElement.classList.toggle('loaded', !failed); image.parentElement.querySelector('span').textContent = '预览暂不可用 · 点击查看'; }
        this.loadImages();
      };
      image.onload = () => done(false); image.onerror = () => done(true); image.src = image.dataset.src;
    }
  }
  reflow() {
    if (!this.active || !this.visible || this.suspended || this.grid.clientWidth < 160 || Math.abs(this.grid.clientWidth - this.width) < 1) return;
    const anchor = this.anchor(), factor = this.width / this.grid.clientWidth; this.width = this.grid.clientWidth;
    this.heights = this.heights.map(height => height * factor);
    for (const [page, data] of this.cache) { data.layout = TimelineLayout.layout(data.items, this.width, data.previous_date); this.heights[page] = data.layout.height; }
    this.positions = TimelineLayout.positions(this.heights); this.grid.style.height = this.positions.at(-1) + 'px';
    for (const page of this.mounted.keys()) this.dispose(page);
    if (anchor) this.scrollToIndex(anchor.index, anchor.delta); this.schedule();
  }
  scrollToIndex(index, delta = 12) {
    const page = Math.floor(index / 60), data = this.cache.get(page);
    const row = data?.layout.rows.find(row => row.cells?.some(cell => cell.index === index % 60));
    window.scrollTo({top: this.top() + this.positions[page] + (row?.top || 0) - delta}); this.schedule();
  }
  renderCalendar() {
    const rail = document.getElementById('timeline-rail'), options = document.getElementById('month-options');
    rail.replaceChildren(); rail.scrollTop = 0; options.replaceChildren();
    for (const container of [rail, options]) {
      let year = '';
      for (const item of this.calendar) {
        if (item.month.slice(0, 4) !== year) {
          year = item.month.slice(0, 4); const heading = this.node('button', year + '年', 'timeline-year');
          heading.onclick = () => this.jump(item); container.append(heading);
        }
        const button = this.node('button', Number(item.month.slice(5)) + '月', 'timeline-month'); button.dataset.month = item.month;
        button.setAttribute('aria-label', item.month.replace('-', '年') + '月，' + item.count.toLocaleString() + '张照片');
        if (container === options) button.append(this.node('small', item.count.toLocaleString() + ' 张'));
        button.onclick = () => this.jump(item); container.append(button);
      }
    }
    this.visibility(this.visible); this.schedule();
  }
  highlightMonth(month) {
    if (!month || this.currentMonth === month) return;
    this.currentMonth = month;
    document.getElementById('month-jump').textContent = month.replace('-', '年') + '月 ▾';
    for (const node of document.querySelectorAll('[data-month]')) {
      node.classList.toggle('current', node.dataset.month === month);
      if (node.dataset.month === month) {
        node.setAttribute('aria-current', 'date');
        const rail = document.getElementById('timeline-rail');
        if (node.parentElement === rail && (node.offsetTop < rail.scrollTop || node.offsetTop + node.offsetHeight > rail.scrollTop + rail.clientHeight)) rail.scrollTop = Math.max(0, node.offsetTop - rail.clientHeight / 2);
      } else node.removeAttribute('aria-current');
    }
  }
  async jump(item) {
    document.getElementById('month-dialog').close();
    if (this.stale || this.calendarRevision !== this.revision) { this.changed('日期已更新，请先更新年月导航'); return; }
    const generation = this.generation, request = this.jumpRequest = (this.jumpRequest || 0) + 1;
    const data = await this.get(Math.floor(item.offset / 60));
    if (!data || generation !== this.generation || request !== this.jumpRequest) return;
    this.scrollToIndex(item.offset, 60); this.highlightMonth(item.month);
  }
  async open(index) {
    if (this.viewerBusy) return;
    this.viewerBusy = true; const generation = this.generation, request = this.viewerRequest = (this.viewerRequest || 0) + 1;
    try {
      const data = await this.get(Math.floor(index / 60));
      if (!data || generation !== this.generation || request !== this.viewerRequest) return false;
      if (!this.suspended) { this.returnScroll = window.scrollY; this.returnId = data.items[index % 60].id; this.returnAnchor = this.anchor(); }
      this.suspended = true; this.viewerIndex = index; document.body.classList.add('viewer-open');
      this.onOpen(data.items[index % 60], index, this.total);
      return true;
    } finally { this.viewerBusy = false; }
  }
  async step(direction) {
    const index = this.viewerIndex + direction;
    if (index < 0 || index >= this.total) return;
    const opened = await this.open(index);
    if (!opened && this.suspended) document.getElementById('photo-position').textContent = '暂时无法加载下一张，请重试或返回更新';
    if (this.stale && this.suspended) document.getElementById('photo-position').textContent += ' · 日期已更新，返回后更新以继续';
  }
  closeViewer() {
    if (!this.suspended) return;
    this.viewerRequest = (this.viewerRequest || 0) + 1;
    this.suspended = false; this.viewerIndex = null; document.body.classList.remove('viewer-open');
    window.scrollTo({top: this.returnScroll}); this.reflow();
    if (this.returnAnchor) this.scrollToIndex(this.returnAnchor.index, this.returnAnchor.delta);
    this.render();
    this.grid.querySelector('[data-photo-id="' + this.returnId + '"]')?.focus({preventScroll: true});
  }
}

if (typeof module !== 'undefined') module.exports = {TimelineLayout, LuzTimeline};
