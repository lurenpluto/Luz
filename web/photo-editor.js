class LuzPhotoEditor {
  constructor({api, onSaved}) {
    Object.assign(this, {api, onSaved});
    this.generation = 0; this.pending = new Set();
    this.$('photo-info').onclick = () => this.open();
    this.$('photo-info-form').onsubmit = event => { event.preventDefault(); this.save(); };
    this.$('photo-info-close').onclick = () => this.$('photo-info-dialog').close();
    this.$('photo-info-reload').onclick = () => this.open();
    this.$('photo-info-dialog').addEventListener('close', () => { this.generation++; });
  }
  $(id) { return document.getElementById(id); }
  show(item) {
    this.close(); this.item = item;
    this.$('photo-info').disabled = false;
  }
  close() {
    this.generation++;
    if (this.$('photo-info-dialog').open) this.$('photo-info-dialog').close();
    this.item = null; this.$('photo-info').disabled = true;
  }
  async open() {
    if (!this.item) return;
    const generation = ++this.generation, item = this.item;
    this.data = null; this.blocked = true;
    this.$('photo-info-fields').disabled = true;
    this.$('photo-info-save').disabled = true;
    this.$('photo-info-reload').hidden = true;
    this.$('photo-info-error').hidden = true;
    this.$('photo-info-status').textContent = '正在读取照片信息…';
    this.$('photo-info-filename').textContent = item.name + (item.original_id ? ' · 当前编辑版' : '');
    for (const key of ['title', 'description', 'tags']) this.$('photo-info-' + key).value = '';
    this.$('photo-info-storage').textContent = '';
    if (!this.$('photo-info-dialog').open) this.$('photo-info-dialog').showModal();
    this.$('photo-info-dialog').scrollTop = 0;
    try {
      const data = await this.api('photo-metadata/' + item.id);
      if (generation !== this.generation) return;
      this.data = data;
      this.$('photo-info-title').value = data.title;
      this.$('photo-info-description').value = data.description;
      this.$('photo-info-tags').value = data.tags.join('\n');
      this.$('photo-info-storage').textContent = (data.exists ? '保存在：' : '保存后将在照片旁创建：') + data.sidecar;
      const languages = [...new Set(Object.values(data.languages || {}).flat())];
      this.$('photo-info-status').textContent = languages.length ? '正在编辑默认语言；保留已有的 ' + languages.join('、') + ' 内容。' : '';
      this.blocked = this.pending.has(item.id);
      if (this.blocked) this.$('photo-info-status').textContent = '上一项保存仍在进行，请稍后重新读取。';
      this.$('photo-info-fields').disabled = this.blocked;
      this.$('photo-info-save').disabled = this.blocked;
      this.$('photo-info-reload').hidden = !this.blocked;
      if (!this.blocked) this.$('photo-info-title').focus({preventScroll:true});
    } catch (error) {
      if (generation !== this.generation) return;
      this.error(error); this.$('photo-info-status').textContent = '';
      this.$('photo-info-reload').hidden = false;
    }
  }
  error(error) {
    this.$('photo-info-error').textContent = error.message;
    this.$('photo-info-error').hidden = false;
  }
  async save() {
    if (!this.item || !this.data || this.blocked || this.pending.has(this.item.id)) return;
    const item = this.item, generation = this.generation, changes = {};
    for (const key of ['title', 'description', 'tags']) {
      const raw = this.$('photo-info-' + key).value;
      const value = key === 'tags' ? [...new Set(raw.split(/\r?\n/).map(tag => tag.trim()).filter(Boolean))] : raw.trim();
      if (JSON.stringify(value) !== JSON.stringify(this.data[key])) changes[key] = value;
    }
    if (!Object.keys(changes).length) { this.$('photo-info-status').textContent = '没有需要保存的修改。'; return; }
    this.pending.add(item.id); this.$('photo-info-save').disabled = true; this.$('photo-info-fields').disabled = true;
    this.$('photo-info-error').hidden = true; this.$('photo-info-status').textContent = '正在保存到照片旁…';
    try {
      const data = await this.api('photo-metadata/' + item.id, {revision: this.data.revision, changes});
      this.onSaved?.(item, data);
      if (generation !== this.generation) return;
      this.data = data;
      for (const key of ['title', 'description', 'tags']) this.$('photo-info-' + key).value = key === 'tags' ? data.tags.join('\n') : data[key];
      this.$('photo-info-storage').textContent = '保存在：' + data.sidecar;
      this.$('photo-info-status').textContent = '已保存，可随照片目录备份与迁移。';
    } catch (error) {
      if (generation !== this.generation) return;
      this.error(error); this.$('photo-info-status').textContent = '';
      if ([409, 503].includes(error.status)) {
        this.blocked = true; this.$('photo-info-reload').hidden = false;
      }
    } finally {
      this.pending.delete(item.id);
      if (generation === this.generation) {
        this.$('photo-info-save').disabled = this.blocked;
        this.$('photo-info-fields').disabled = this.blocked;
      }
    }
  }
}
if (typeof module !== 'undefined') module.exports = {LuzPhotoEditor};
