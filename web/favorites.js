class LuzFavorites {
  constructor({api, button, message, onChange, onError}) {
    Object.assign(this, {api, button, message, onChange, onError});
    this.request = 0; this.pending = new Set();
    button.onclick = () => this.toggle();
  }
  render() {
    const saved = !!this.item?.favorite;
    this.button.textContent = saved ? '★ 已收藏' : '☆ 收藏';
    this.button.setAttribute('aria-pressed', String(saved));
    this.button.setAttribute('aria-label', saved ? '取消收藏' : '收藏照片');
    this.button.disabled = !this.item || this.loading || this.unavailable || this.pending.has(this.item.id);
  }
  async show(item) {
    this.item = item; const request = ++this.request;
    this.message.textContent = ''; this.unavailable = false; this.loading = true; this.render();
    if (this.pending.has(item.id)) { this.loading = false; return; }
    try {
      const result = await this.api('favorites/' + item.id);
      if (request !== this.request) return;
      item.favorite = result.favorite; item.favoriteRevision = result.revision;
      if (result.warning) this.message.textContent = result.warning;
    } catch (error) {
      if (request !== this.request) return;
      this.unavailable = true; this.message.textContent = '无法确认收藏状态，请重试。';
      const retry = document.createElement('button'); retry.textContent = '重试'; retry.onclick = () => this.show(item); this.message.append(retry);
      if (error.login) this.onError(error);
      return;
    } finally { if (request === this.request) { this.loading = false; this.render(); } }
  }
  async toggle() {
    const item = this.item;
    if (!item || this.loading || this.unavailable || this.pending.has(item.id)) return;
    this.pending.add(item.id); this.message.textContent = '正在保存…'; this.render();
    try {
      const result = await this.api('favorites/' + item.id, {favorite: !item.favorite, revision: item.favoriteRevision || 'missing'});
      item.favorite = result.favorite; item.favoriteRevision = result.revision;
      if (this.item?.id === item.id) { this.item.favorite = result.favorite; this.item.favoriteRevision = result.revision; }
      this.onChange(result);
      if (this.item?.id === item.id) this.message.textContent = result.favorite ? '收藏已随照片目录保存，原照片保持不变' : '已取消收藏';
    } catch (error) {
      if (this.item?.id === item.id) {
        this.message.textContent = '收藏未保存：' + error.message;
        if (error.status === 409) {
          this.unavailable = true;
          const retry = document.createElement('button'); retry.textContent = '重新读取收藏'; retry.onclick = () => this.show(item); this.message.append(retry);
        }
        if (error.login) this.onError(error);
      }
    } finally { this.pending.delete(item.id); this.render(); }
  }
  close() { this.item = null; this.request++; this.loading = false; }
}
if (typeof module !== 'undefined') module.exports = {LuzFavorites};
