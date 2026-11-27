class LuzMaps {
  constructor({api, onError}) {
    Object.assign(this, {api, onError}); this.generation = 0;
    this.$('maps-form').onsubmit = event => {event.preventDefault(); this.save();};
    this.$('maps-provider').onchange = () => {this.$('maps-key').value = ''; this.hint();};
    this.$('maps-reload').onclick = () => this.loadSettings();
    this.$('place-retry').onclick = () => {if (this.item) this.open(this.item);};
  }
  $(id) {return document.getElementById(id);}
  hint() {
    const google = this.$('maps-provider').value === 'google';
    this.$('maps-help').textContent = google ? 'Google：启用 Geocoding API 与 Maps Static API，并开启结算。使用后台可调用的 Key；不要使用仅限网页 Referer 的 Key。地图请求从运行 Luz 的电脑发出。' : '高德：使用 Web 服务类型 Key。Luz 会通过官方接口转换 GPS 坐标，再查询城市和静态地图。';
    this.$('maps-key').placeholder = this.config?.key_configured && this.config.provider === this.$('maps-provider').value ? '已保存，留空保持原 Key' : '填写所选服务的 API Key';
  }
  async loadSettings() {
    if (this.saving) return;
    const generation = this.settingsGeneration = (this.settingsGeneration || 0) + 1;
    this.$('maps-fields').disabled = true; this.$('maps-status').textContent = '正在读取地图设置…';
    try {
      const config = await this.api('map-settings');
      if (generation !== this.settingsGeneration) return;
      this.config = config;
      this.$('maps-provider').value = config.provider; this.$('maps-enabled').checked = config.enabled;
      this.$('maps-show').checked = config.show_map; this.$('maps-key').value = ''; this.$('maps-clear').checked = false;
      this.$('maps-fields').disabled = false; this.hint();
      this.$('maps-status').textContent = config.enabled ? '已启用，仅在打开照片详情时查询。' : '尚未启用，继续显示照片原有坐标。';
    } catch (error) {this.$('maps-status').textContent = error.message; this.onError?.(error,this.$('maps-status'));}
  }
  async save() {
    if (!this.config || this.saving) return;
    this.saving = true; this.$('maps-fields').disabled = true; this.$('maps-status').textContent = '正在保存…';
    const clear = this.$('maps-clear').checked;
    try {
      const config = await this.api('map-settings', {revision:this.config.revision, provider:this.$('maps-provider').value,
        enabled:clear ? false : this.$('maps-enabled').checked, show_map:this.$('maps-show').checked,
        key:clear ? '' : this.$('maps-key').value.trim() || null});
      this.config = config; this.$('maps-key').value = ''; this.$('maps-clear').checked = false; this.$('maps-enabled').checked = config.enabled; this.hint();
      this.$('maps-status').textContent = config.enabled ? '已保存。打开一张有 GPS 的照片详情即可查询；保存设置不会调用地图服务。' : '已关闭在线查询。';
    } catch (error) {this.$('maps-status').textContent = error.message; this.onError?.(error,this.$('maps-status'));}
    finally {this.saving = false; this.$('maps-fields').disabled = false;}
  }
  close() {
    this.generation++; this.controller?.abort(); this.item = null;
    this.$('place-card').replaceChildren(); this.$('place-label').textContent = ''; this.$('place-status').textContent = '';
    this.$('place-attribution').textContent = ''; this.$('place-retry').hidden = true; this.$('place-settings').hidden = true;
    this.$('place-section').hidden = true;
  }
  async open(item) {
    this.close(); this.item = item; const generation = this.generation;
    this.controller = new AbortController(); this.$('place-section').hidden = false; this.$('place-status').textContent = '正在查询城市与地图…';
    try {
      const result = await this.api('photo-place/' + item.id, undefined, this.controller.signal);
      if (generation !== this.generation) return;
      if (result.state === 'disabled') {
        this.$('place-status').textContent = '配置地图服务后，可在这里查看城市和小地图。'; this.$('place-settings').hidden = false; return;
      }
      if (!['google','amap'].includes(result.provider)) throw new Error('位置尚未就绪，请稍后重试。');
      this.$('place-label').textContent = result.label || '';
      this.$('place-attribution').textContent = result.attribution;
      this.$('place-status').textContent = result.error || (result.label ? '' : '未查询到城市名称');
      this.$('place-retry').hidden = !result.error;
      const link = new URL(result.link);
      if (link.protocol !== 'https:' || !['www.google.com','uri.amap.com'].includes(link.hostname)) throw new Error('地图链接不可用');
      this.$('location-map').href = link.href;
      this.$('location-privacy').textContent = '位置查询与地图由 ' + result.attribution + ' 提供；原照片不会上传。';
      if (result.map_url) {
        if (!result.map_url.startsWith('/photo-album/api/photo-map/' + item.id + '?ticket=')) throw new Error('地图地址不可用');
        const anchor = document.createElement('a'), image = document.createElement('img');
        anchor.href = link.href; anchor.target = '_blank'; anchor.rel = 'noopener noreferrer'; anchor.referrerPolicy = 'no-referrer'; anchor.setAttribute('aria-label','在地图中查看拍摄位置');
        image.alt = '拍摄位置地图'; image.width = 400; image.height = 260;
        image.onerror = () => {if (generation === this.generation) {this.$('place-card').replaceChildren(); this.$('place-status').textContent = '地图加载失败，请检查静态地图权限、额度或网络。'; this.$('place-retry').hidden = false;}};
        image.src = result.map_url; anchor.append(image); this.$('place-card').append(anchor);
      }
    } catch (error) {
      if (generation !== this.generation || error.name === 'AbortError') return;
      this.$('place-status').textContent = error.message; this.$('place-retry').hidden = false; this.onError?.(error,this.$('place-status'));
    }
  }
}
if (typeof module !== 'undefined') module.exports = {LuzMaps};
