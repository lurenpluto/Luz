class LuzPhotoEditor {
  constructor({api, onSaved, onError, maps}) {
    Object.assign(this, {api, onSaved, onError, maps});
    this.generation = 0; this.pending = new Set(); this.drafts = new Map();
    this.$('location-retry').onclick = () => this.loadLocation(true);
    this.$('photo-info').onclick = () => this.toggle();
    this.$('photo-info-form').onsubmit = event => { event.preventDefault(); this.save(); };
    this.$('photo-info-close').onclick = () => this.hide(true);
    this.$('photo-info-reload').onclick = () => this.open(true);
    this.$('photo-info-form').addEventListener('input', () => { this.stash(); this.$('photo-info-status').textContent = '有未保存的修改'; });
  }
  $(id) { return document.getElementById(id); }
  values() {
    return Object.fromEntries(['title', 'description', 'tags'].map(key => {
      const raw = this.$('photo-info-' + key).value;
      return [key, key === 'tags' ? [...new Set(raw.split(/\r?\n/).map(tag => tag.trim()).filter(Boolean))] : raw.trim()];
    }));
  }
  stash() {
    if (!this.item || !this.data || this.pending.has(this.item.id)) return;
    const values = this.values();
    if (Object.keys(values).some(key => JSON.stringify(values[key]) !== JSON.stringify(this.data[key])))
      this.drafts.set(this.item.id, {data:this.data, values});
    else this.drafts.delete(this.item.id);
  }
  show(item) {
    this.stash(); this.maps?.close(); clearTimeout(this.locationTimer); this.generation++; this.item = item; this.data = null;
    this.$('photo-info').disabled = false;
    if (this.expanded) return this.open();
  }
  layout(expanded) {
    this.expanded = expanded; this.$('photo-details').hidden = !expanded;
    this.$('viewer').classList.toggle('details-open', expanded);
    this.$('photo-info').setAttribute('aria-expanded', String(expanded));
  }
  hide(focus = false) {
    this.stash(); this.maps?.close(); clearTimeout(this.locationTimer); this.generation++; this.layout(false); this.data = null;
    if (focus) this.$('photo-info').focus({preventScroll:true});
  }
  close() {
    this.hide(); this.item = null; this.data = null; this.$('photo-info').disabled = true;
  }
  toggle() { return this.expanded ? this.hide(true) : this.open(); }
  renderFacts() {
    const item = this.item, list = this.$('photo-facts'); list.replaceChildren();
    const labels = {exif:'拍摄时间',filename:'文件名日期',folder:'相册目录日期',mtime:'文件修改时间'};
    const facts = [
      [labels[item.date_source] || '日期', item.date_precision === 'day' ? item.photo_date : item.timeline_at?.replace('T',' ')],
      ['照片文件',item.name], ['尺寸',item.width && item.height ? `${item.width} × ${item.height} · ${((item.width * item.height) / 1e6).toFixed(1)} MP` : '正在整理尺寸'],
      ['文件大小',Number.isFinite(item.size) ? (item.size / 1024 / 1024).toFixed(2) + ' MB' : null],
      ['照片来源',item.source_name], ['文件夹',item.folder || '来源根目录'],
      ['文件版本',item.original_id ? '编辑版 · 原版保留在原目录' : item.has_aae ? '有 AAE 编辑记录' : null]
    ];
    for (const [label, value] of facts) if (value) {
      const term = document.createElement('dt'), detail = document.createElement('dd'); term.textContent = label; detail.textContent = value; list.append(term, detail);
    }
  }
  async open(discard = false) {
    if (!this.item) return;
    if (discard) this.drafts.delete(this.item.id); else this.stash();
    const generation = ++this.generation, item = this.item;
    this.data = null; this.blocked = true; this.layout(true); this.renderFacts(); this.loadLocation();
    this.$('photo-info-fields').disabled = true; this.$('photo-info-save').disabled = true;
    this.$('photo-info-reload').hidden = true; this.$('photo-info-error').hidden = true;
    this.$('photo-info-status').textContent = '正在读取照片信息…';
    for (const key of ['title','description','tags']) this.$('photo-info-' + key).value = '';
    this.$('photo-info-storage').textContent = ''; this.$('photo-details').scrollTop = 0;
    try {
      const remote = await this.api('photo-metadata/' + item.id);
      if (generation !== this.generation) return;
      const draft = this.drafts.get(item.id), values = draft?.values || remote;
      this.data = draft?.data || remote;
      for (const key of ['title','description','tags']) this.$('photo-info-' + key).value = key === 'tags' ? values.tags.join('\n') : values[key];
      this.$('photo-info-storage').textContent = (remote.exists ? '保存在：' : '保存时创建：') + remote.sidecar;
      const languages = [...new Set(Object.values(remote.languages || {}).flat())];
      this.$('photo-info-status').textContent = draft ? '已恢复本页未保存的修改' : languages.length ? '编辑默认语言，保留 ' + languages.join('、') : '';
      this.blocked = this.pending.has(item.id) || !!draft && draft.data.revision !== remote.revision;
      if (this.pending.has(item.id)) this.$('photo-info-status').textContent = '正在保存，请稍后重新读取。';
      else if (this.blocked) this.error(new Error('照片信息已在外部更新；草稿仍保留，请复制需要的文字后重新读取。'));
      this.$('photo-info-fields').disabled = this.pending.has(item.id);
      this.$('photo-info-save').disabled = this.blocked; this.$('photo-info-reload').hidden = !this.blocked;
    } catch (error) {
      if (generation !== this.generation) return;
      this.error(error); this.$('photo-info-status').textContent = ''; this.$('photo-info-reload').hidden = false;
    }
  }
  async loadLocation(retry = false, started = Date.now()) {
    clearTimeout(this.locationTimer);
    if (!this.item || !this.expanded) return;
    const generation = this.generation, item = this.item;
    this.$('location-status').textContent = '正在读取拍摄位置…';
    for (const id of ['location-coordinates','location-map','location-privacy','location-retry']) this.$(id).hidden = true;
    this.$('location-map').removeAttribute('href');
    this.$('location-privacy').textContent = '点击后会向 OpenStreetMap 提供此坐标。';
    this.maps?.close();
    try {
      const result = await this.api('photo-location/' + item.id + (retry ? '?retry=1' : ''));
      if (generation !== this.generation || !this.expanded) return;
      if (result.state === 'pending') {
        if (Date.now() - started < 30000) this.locationTimer = setTimeout(() => this.loadLocation(false,started),1000);
        else { this.$('location-status').textContent = '位置仍在后台读取，稍后可重试。'; this.$('location-retry').hidden = false; }
        return;
      }
      if (result.state === 'empty') { this.$('location-status').textContent = '未读取到 GPS 位置信息'; return; }
      if (result.state !== 'ready' || !Number.isFinite(result.latitude) || !Number.isFinite(result.longitude) || Math.abs(result.latitude)>90 || Math.abs(result.longitude)>180) throw new Error('暂时无法读取拍摄位置');
      const lat = result.latitude.toFixed(6), lon = result.longitude.toFixed(6);
      this.$('location-coordinates').textContent = Math.abs(result.latitude).toFixed(6) + '° ' + (result.latitude<0?'S':'N') + ' · ' + Math.abs(result.longitude).toFixed(6) + '° ' + (result.longitude<0?'W':'E');
      this.$('location-map').href = 'https://www.openstreetmap.org/?mlat=' + lat + '&mlon=' + lon + '#map=16/' + lat + '/' + lon;
      this.$('location-status').textContent = '';
      for (const id of ['location-coordinates','location-map','location-privacy']) this.$(id).hidden = false;
      this.maps?.open(item);
    } catch (error) {
      if (generation !== this.generation || !this.expanded) return;
      this.$('location-status').textContent = error.message; this.$('location-retry').hidden = false;
      this.onError?.(error,this.$('location-status'));
    }
  }
  error(error) {
    this.$('photo-info-error').textContent = error.message; this.$('photo-info-error').hidden = false;
    this.onError?.(error,this.$('photo-info-error'));
  }
  async save() {
    if (!this.item || !this.data || this.blocked || this.pending.has(this.item.id)) return;
    const item = this.item, generation = this.generation, values = this.values(), changes = {};
    for (const key of Object.keys(values)) if (JSON.stringify(values[key]) !== JSON.stringify(this.data[key])) changes[key] = values[key];
    if (!Object.keys(changes).length) { this.$('photo-info-status').textContent = '没有需要保存的修改。'; return; }
    this.stash(); this.pending.add(item.id); this.$('photo-info-save').disabled = true; this.$('photo-info-fields').disabled = true;
    this.$('photo-info-error').hidden = true; this.$('photo-info-status').textContent = '正在保存…';
    try {
      const data = await this.api('photo-metadata/' + item.id, {revision:this.data.revision, changes});
      this.drafts.delete(item.id); this.onSaved?.(item,data);
      if (generation !== this.generation) return;
      this.data = data;
      for (const key of ['title','description','tags']) this.$('photo-info-' + key).value = key === 'tags' ? data.tags.join('\n') : data[key];
      this.$('photo-info-storage').textContent = '保存在：' + data.sidecar; this.$('photo-info-status').textContent = '已保存';
    } catch (error) {
      if (generation !== this.generation) return;
      this.error(error); this.$('photo-info-status').textContent = '';
      if ([409,503].includes(error.status)) { this.blocked = true; this.$('photo-info-reload').hidden = false; }
    } finally {
      this.pending.delete(item.id);
      if (generation === this.generation) { this.$('photo-info-save').disabled = this.blocked; this.$('photo-info-fields').disabled = false; }
      else if (this.expanded && this.item?.id === item.id) { this.data = null; this.open(); }
    }
  }
}
if (typeof module !== 'undefined') module.exports = {LuzPhotoEditor};
