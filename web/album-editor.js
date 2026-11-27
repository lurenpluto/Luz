class LuzAlbumEditor {
  constructor({api, onSaved, onHeading, onError}) {
    Object.assign(this, {api, onSaved, onHeading, onError});
    this.generation = 0; this.summaryGeneration = 0; this.pickerGeneration = 0;
    for (const id of ['edit-photo-album', 'edit-collection']) this.$(id).onclick = () => this.open();
    this.$('album-edit-form').onsubmit = event => { event.preventDefault(); this.save(); };
    this.$('album-edit-cancel').onclick = () => this.$('album-edit-dialog').close();
    this.$('album-edit-dialog').addEventListener('close', () => { this.generation++; this.pickerGeneration++; clearTimeout(this.searchTimer); });
    this.$('album-edit-reload').onclick = () => this.open();
    this.$('album-cover-choose').onclick = () => { this.$('album-cover-picker').hidden = false; this.loadCandidates(0); };
    this.$('album-cover-auto').onclick = () => { this.coverDirty = true; this.coverId = null; this.renderCover(); };
    this.$('album-cover-previous').onclick = () => this.loadCandidates(Math.max(0, (this.candidates?.offset || 0) - 60));
    this.$('album-cover-next').onclick = () => { if (this.candidates?.next !== null) this.loadCandidates(this.candidates.next); };
    this.$('album-cover-retry').onclick = () => this.loadCandidates(0);
    this.$('album-cover-search').oninput = () => { clearTimeout(this.searchTimer); this.searchTimer = setTimeout(() => this.loadCandidates(0), 250); };
  }
  $(id) { return document.getElementById(id); }
  async context(route, hidden = false, force = false) {
    const scope = !hidden && route?.source && route.path !== null ? {source: route.source, path: route.path} : null;
    this.$('photo-album-info').hidden = !scope || !route.photos;
    this.$('edit-collection').hidden = !scope || !!route.photos;
    const key = scope ? JSON.stringify(scope) : '';
    if (!force && key === this.key) return;
    this.scope = scope; this.key = key; this.data = null;
    const generation = ++this.summaryGeneration;
    this.$('photo-album-description').textContent = ''; this.$('photo-album-warning').textContent = '';
    if (!scope) return;
    try {
      const data = await this.api('album-metadata?' + new URLSearchParams(scope));
      if (generation !== this.summaryGeneration) return;
      this.data = data;
      this.$('photo-album-description').textContent = data.description;
      this.$('photo-album-warning').textContent = data.metadata_error || (data.cover_missing ? '指定封面暂不可用，当前使用自动封面。' : '');
      this.onHeading();
    } catch (error) {
      if (generation === this.summaryGeneration) this.$('photo-album-warning').textContent = error.message;
    }
  }
  async open() {
    if (!this.scope || this.saving) return;
    this.editScope = {...this.scope};
    const generation = ++this.generation;
    this.$('album-edit-location').textContent = this.editScope.path || '来源根目录';
    this.$('album-edit-form').reset(); this.$('album-edit-fields').disabled = true;
    this.$('album-edit-save').disabled = true; this.$('album-edit-reload').hidden = true;
    this.$('album-edit-error').hidden = true; this.$('album-cover-picker').hidden = true;
    this.$('album-edit-status').textContent = '正在读取相册信息…';
    this.$('album-cover-current').hidden = true; this.$('album-cover-label').textContent = '';
    this.$('album-cover-grid').replaceChildren();
    if (!this.$('album-edit-dialog').open) this.$('album-edit-dialog').showModal();
    try {
      const data = await this.api('album-metadata?' + new URLSearchParams(this.editScope));
      if (generation !== this.generation) return;
      this.editData = data; this.coverDirty = false; this.coverId = data.cover_photo_id;
      this.$('album-edit-name').value = data.title;
      this.$('album-edit-description').value = data.description;
      this.$('album-edit-status').textContent = data.album_id ? '信息随相册目录保存。' : '保存时会在目录内创建相册元数据。';
      this.renderCover();
      if (data.metadata_error) throw new Error(data.metadata_error);
      this.$('album-edit-fields').disabled = false; this.$('album-edit-save').disabled = false;
      this.$('album-edit-name').focus({preventScroll: true});
      this.$('album-edit-dialog').scrollTop = 0;
    } catch (error) {
      if (generation === this.generation) this.error(error);
    }
  }
  error(error) {
    this.$('album-edit-error').textContent = error.message;
    this.$('album-edit-error').hidden = false; this.$('album-edit-reload').hidden = false;
    if (error.login) this.onError(error, this.$('album-edit-error'));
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
        button.append(image, label); button.onclick = () => { this.coverDirty = true; this.coverId = item.id; this.renderCover(); this.$('album-cover-picker').hidden = true; this.$('album-cover-choose').focus(); };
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
    if (this.saving || !this.editData || this.$('album-edit-save').disabled) return;
    const generation = this.generation, scope = {...this.editScope};
    const changes = {title: this.$('album-edit-name').value.trim(), description: this.$('album-edit-description').value.trim()};
    if (this.coverDirty) changes.cover_photo_id = this.coverId;
    this.saving = true; this.$('album-edit-fields').disabled = true; this.$('album-edit-save').disabled = true;
    this.$('album-edit-error').hidden = true; this.$('album-edit-reload').hidden = true;
    this.$('album-edit-status').textContent = '正在保存到相册目录…';
    try {
      const result = await this.api('album-metadata', {...scope, revision: this.editData.revision, changes});
      if (generation === this.generation) this.$('album-edit-dialog').close();
      this.onSaved(scope, result);
    } catch (error) {
      if (generation !== this.generation) return;
      this.$('album-edit-status').textContent = '本次保存未确认成功。'; this.error(error);
      if (error.status !== 409 && !error.login) { this.$('album-edit-fields').disabled = false; this.$('album-edit-save').disabled = false; }
    } finally { this.saving = false; }
  }
}
if (typeof module !== 'undefined') module.exports = {LuzAlbumEditor};
