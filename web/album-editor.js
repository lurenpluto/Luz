class LuzAlbumEditor {
  constructor({api, onSaved, onHeading, onError, getFacts}) {
    Object.assign(this, {api, onSaved, onHeading, onError, getFacts});
    this.generation = 0; this.summaryGeneration = 0; this.pickerGeneration = 0;
    this.drafts = new Map(); this.pending = new Set();
    this.$('album-info-toggle').onclick = () => this.expanded ? this.hide(true) : this.open();
    this.$('album-edit-form').onsubmit = event => { event.preventDefault(); this.save(); };
    this.$('album-edit-form').addEventListener('input', () => { this.stash(); this.$('album-edit-status').textContent = '有未保存的修改'; });
    this.$('album-edit-cancel').onclick = () => this.hide(true);
    this.$('album-edit-reload').onclick = () => this.open(true);
    this.$('set-album-cover').onclick = () => this.setCover();
    this.$('album-cover-choose').onclick = () => { this.$('album-cover-picker').hidden = false; this.loadCandidates(0); };
    this.$('album-cover-auto').onclick = () => { this.coverDirty = true; this.coverId = null; this.renderCover(); this.stash(); };
    this.$('album-cover-previous').onclick = () => this.loadCandidates(Math.max(0,(this.candidates?.offset || 0)-60));
    this.$('album-cover-next').onclick = () => { if (this.candidates?.next !== null) this.loadCandidates(this.candidates.next); };
    this.$('album-cover-retry').onclick = () => this.loadCandidates(0);
    this.$('album-cover-search').oninput = () => { clearTimeout(this.searchTimer); this.searchTimer = setTimeout(() => this.loadCandidates(0),250); };
  }
  $(id) { return document.getElementById(id); }
  scopeKey(scope) { return scope ? JSON.stringify({source:scope.source,path:scope.path}) : ''; }
  stash() {
    if (!this.editData || !this.editScope || this.pending.has(this.scopeKey(this.editScope))) return;
    const values = {title:this.$('album-edit-name').value.trim(), description:this.$('album-edit-description').value.trim()};
    const key = this.scopeKey(this.editScope);
    if (this.coverDirty || Object.keys(values).some(k => values[k] !== this.editData[k])) this.drafts.set(key,{data:this.editData,values,coverDirty:this.coverDirty,coverId:this.coverId});
    else this.drafts.delete(key);
  }
  hide(focus = false) {
    this.stash(); this.generation++; this.pickerGeneration++; clearTimeout(this.searchTimer);
    this.editData = null; this.expanded = false; this.$('album-details').hidden = true;
    document.body.classList.remove('album-details-open'); this.$('album-info-toggle').setAttribute('aria-expanded','false');
    if (focus) this.$('album-info-toggle').focus({preventScroll:true});
  }
  async context(route, hidden = false, force = false) {
    const scope = !hidden && route?.source && route.path !== null ? {source:route.source,path:route.path} : null;
    const key = this.scopeKey(scope);
    this.$('album-info-toggle').hidden = !scope;
    if (!force && key === this.key) { this.renderFacts(); return; }
    if (key !== this.key) { this.hide(); this.editData = null; this.editScope = null; }
    this.scope = scope; this.key = key; this.data = null;
    const generation = ++this.summaryGeneration;
    if (!scope) return;
    try {
      const data = await this.api('album-metadata?' + new URLSearchParams(scope));
      if (generation !== this.summaryGeneration) return;
      this.data = data; this.onHeading?.(); this.renderFacts(); this.coverButton();
    } catch (error) {
      if (generation === this.summaryGeneration) this.$('album-info-toggle').title = error.message;
    }
  }
  renderFacts() {
    const list = this.$('album-facts'); list.replaceChildren();
    for (const [label,value] of this.getFacts?.() || []) if (value) {
      const term = document.createElement('dt'),detail = document.createElement('dd');term.textContent = label;detail.textContent = value;list.append(term,detail);
    }
    this.$('album-data-warning').textContent = this.data?.metadata_error || (this.data?.cover_missing ? '指定封面暂不可用，当前使用自动封面。' : '');
  }
  async open(discard = false) {
    if (!this.scope) return;
    const key = this.scopeKey(this.scope);
    if (discard) this.drafts.delete(key); else this.stash();
    this.editScope = {...this.scope}; this.editData = null; this.blocked = true;
    const generation = ++this.generation;
    this.expanded = true; this.$('album-details').hidden = false; document.body.classList.add('album-details-open');
    this.$('album-info-toggle').setAttribute('aria-expanded','true');
    this.$('album-edit-fields').disabled = true; this.$('album-edit-save').disabled = true;
    this.$('album-edit-reload').hidden = true; this.$('album-edit-error').hidden = true; this.$('album-cover-picker').hidden = true;
    this.$('album-edit-name').value = ''; this.$('album-edit-description').value = '';
    this.$('album-edit-status').textContent = '正在读取相册信息…'; this.$('album-cover-current').hidden = true;
    this.$('album-cover-label').textContent = ''; this.$('album-cover-grid').replaceChildren(); this.$('album-details').scrollTop = 0; this.renderFacts();
    try {
      const remote = await this.api('album-metadata?' + new URLSearchParams(this.editScope));
      if (generation !== this.generation) return;
      if (remote.metadata_error) throw new Error(remote.metadata_error);
      const draft = this.drafts.get(key), values = draft?.values || remote;
      this.data = remote; this.editData = draft?.data || remote;
      this.coverDirty = !!draft?.coverDirty; this.coverId = draft ? draft.coverId : remote.cover_photo_id;
      this.$('album-edit-name').value = values.title; this.$('album-edit-description').value = values.description;
      this.$('album-edit-status').textContent = draft ? '已恢复本页未保存的修改' : '';
      this.renderCover(); this.renderFacts();
      this.blocked = this.pending.has(key) || !!draft && draft.data.revision !== remote.revision;
      if (this.pending.has(key)) this.$('album-edit-status').textContent = '正在保存，请稍后重新读取。';
      else if (this.blocked) this.error(new Error('相册信息已在外部更新；草稿仍保留，请复制需要的文字后重新读取。'));
      this.$('album-edit-fields').disabled = this.pending.has(key); this.$('album-edit-save').disabled = this.blocked;
      this.$('album-edit-reload').hidden = !this.blocked;
    } catch (error) { if (generation === this.generation) { this.$('album-edit-status').textContent = '';this.error(error); } }
  }
  error(error) {
    this.$('album-edit-error').textContent = error.message; this.$('album-edit-error').hidden = false; this.$('album-edit-reload').hidden = false;
    if (error.login) this.onError?.(error,this.$('album-edit-error'));
  }
  showPhoto(item) { this.photoGeneration = (this.photoGeneration || 0)+1; this.photo = item; this.$('cover-message').textContent = '';this.coverButton(); }
  closePhoto() { this.photoGeneration = (this.photoGeneration || 0)+1; this.photo = null; }
  coverButton() {
    const button = this.$('set-album-cover'), scope = this.scope, item = this.photo;
    button.hidden = !scope || !item || scope.source !== item.source_id || !!scope.path && item.folder !== scope.path && !item.folder?.startsWith(scope.path+'/');
    const selected = this.data?.cover_photo_id === item?.id && !!item;
    button.disabled = this.settingCover || selected;
    button.textContent = selected ? '已设为封面' : '设为封面';
    button.title = scope ? '设为「' + (this.data?.title || scope.path.split('/').at(-1) || '来源根目录') + '」的封面' : '';
  }
  async setCover() {
    if (this.settingCover || !this.photo || !this.scope || this.$('set-album-cover').hidden) return;
    const scope = {...this.scope}, photo = this.photo, generation = this.photoGeneration, key = this.scopeKey(scope);
    if (this.pending.has(key)) { this.$('cover-message').textContent = '相册信息正在保存，请稍后再设封面。'; return; }
    this.stash(); this.settingCover = true; this.coverButton(); this.$('cover-message').textContent = '正在设置封面…';
    try {
      const previous = await this.api('album-metadata?' + new URLSearchParams(scope));
      if (previous.metadata_error) throw new Error(previous.metadata_error);
      const result = await this.api('album-metadata',{...scope, revision:previous.revision, changes:{cover_photo_id:photo.id}});
      const draft = this.drafts.get(key);
      if (draft?.data.revision === previous.revision) this.drafts.set(key,{...draft,data:result,coverDirty:false,coverId:result.cover_photo_id});
      if (key === this.key) this.data = result;
      if (this.scopeKey(this.editScope) === key && this.editData?.revision === previous.revision) {
        this.editData = result; this.coverDirty = false; this.coverId = result.cover_photo_id; this.renderCover();
      }
      this.onSaved?.(scope,result);
      if (generation === this.photoGeneration) this.$('cover-message').textContent = '已设为「' + (result.title || scope.path.split('/').at(-1) || '来源根目录') + '」的封面';
    } catch (error) {
      if (generation === this.photoGeneration) { this.$('cover-message').textContent = error.message;this.onError?.(error,this.$('cover-message')); }
    } finally { this.settingCover = false;this.coverButton(); }
  }
  renderCover() {
    const selected = this.coverDirty ? !!this.coverId : !!this.editData?.cover;
    this.$('album-cover-current').hidden = !this.coverId;
    if (this.coverId) this.$('album-cover-current').src = '/photo-album/thumb/' + this.coverId;
    else this.$('album-cover-current').removeAttribute('src');
    this.$('album-cover-label').textContent = !selected ? '自动选择最新照片' : this.coverId ? '使用指定照片作为封面' : '指定照片暂不可用，保留原选择';
    this.$('album-cover-auto').disabled = !selected;
    for (const button of this.$('album-cover-grid').querySelectorAll('button')) button.setAttribute('aria-pressed', String(button.dataset.photoId === this.coverId));
  }
  async loadCandidates(offset) {
    if (!this.editScope || this.saving) return;
    const generation = ++this.pickerGeneration, dialogGeneration = this.generation;
    const query = this.$('album-cover-search').value.trim();
    const params = new URLSearchParams({source: this.editScope.source, album: this.editScope.path, sort: 'timeline', offset, q: query});
    if (offset && this.candidateQuery === query && this.candidates?.revision) params.set('revision', this.candidates.revision);
    this.$('album-cover-previous').disabled = this.$('album-cover-next').disabled = true;
    this.$('album-cover-grid').replaceChildren();
    this.$('album-cover-status').textContent = '正在读取候选照片…'; this.$('album-cover-retry').hidden = true;
    try {
      const result = await this.api('photos?' + params);
      if (generation !== this.pickerGeneration || dialogGeneration !== this.generation) return;
      this.candidates = result; this.candidateQuery = query;
      this.$('album-cover-grid').replaceChildren();
      for (const item of result.items) {
        const button = document.createElement('button'); button.type = 'button'; button.dataset.photoId = item.id;
        button.setAttribute('aria-label', '选择封面 ' + item.name); button.setAttribute('aria-pressed', String(item.id === this.coverId));
        const image = document.createElement('img'); image.alt = ''; image.loading = 'lazy'; image.decoding = 'async'; image.src = '/photo-album/thumb/' + item.id;
        const label = document.createElement('span'); label.textContent = item.name;
        button.append(image, label); button.onclick = () => { this.coverDirty = true; this.coverId = item.id; this.renderCover(); this.stash(); this.$('album-cover-picker').hidden = true; this.$('album-cover-choose').focus(); };
        this.$('album-cover-grid').append(button);
      }
      this.$('album-cover-status').textContent = result.total ? `${result.offset + 1}–${result.offset + result.items.length} / ${result.total.toLocaleString()} 张照片` : '这个范围没有可选照片。';
      this.$('album-cover-previous').disabled = result.offset === 0; this.$('album-cover-next').disabled = result.next === null;
    } catch (error) {
      if (generation !== this.pickerGeneration || dialogGeneration !== this.generation) return;
      this.$('album-cover-status').textContent = error.message; this.$('album-cover-retry').hidden = false;
      if (error.login) this.onError(error, this.$('album-cover-status'));
    }
  }
  async save() {
    if (!this.editData || this.blocked || this.$('album-edit-save').disabled) return;
    const generation = this.generation, scope = {...this.editScope}, key = this.scopeKey(scope);
    if (this.pending.has(key) || this.settingCover) return;
    const changes = {};
    for (const [key,id] of [['title','album-edit-name'],['description','album-edit-description']]) {
      const value = this.$(id).value.trim(); if (value !== this.editData[key]) changes[key] = value;
    }
    if (this.coverDirty) changes.cover_photo_id = this.coverId;
    if (!Object.keys(changes).length) { this.$('album-edit-status').textContent = '没有需要保存的修改。';return; }
    this.stash(); this.pending.add(key); this.saving = true;
    this.$('album-edit-fields').disabled = true; this.$('album-edit-save').disabled = true;
    this.$('album-edit-error').hidden = true; this.$('album-edit-reload').hidden = true; this.$('album-edit-status').textContent = '正在保存…';
    try {
      const result = await this.api('album-metadata',{...scope,revision:this.editData.revision,changes});
      this.drafts.delete(key); if (key === this.key) this.data = result;
      if (generation === this.generation) {
        this.editData = result; this.coverDirty = false; this.coverId = result.cover_photo_id;
        this.$('album-edit-name').value = result.title; this.$('album-edit-description').value = result.description;
        this.renderCover(); this.$('album-edit-status').textContent = '已保存';
      }
      this.onSaved?.(scope,result);
    } catch (error) {
      if (generation !== this.generation) return;
      this.$('album-edit-status').textContent = ''; this.error(error);
      if ([409,503].includes(error.status) || error.login) this.blocked = true;
    } finally {
      this.pending.delete(key);this.saving = false;
      if (generation === this.generation) { this.$('album-edit-fields').disabled = false; this.$('album-edit-save').disabled = this.blocked; }
      else if (this.expanded && this.scopeKey(this.editScope) === key) { this.editData = null; this.open(); }
    }
  }
}
if (typeof module !== 'undefined') module.exports = {LuzAlbumEditor};
