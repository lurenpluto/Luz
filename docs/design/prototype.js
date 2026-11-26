const D = window.LUZ_DESIGN;
history.scrollRestoration='manual';
const $ = id => document.getElementById(id);
const albumById = new Map(D.albums.map(album => [album.id, album]));
const photos = D.groups.flatMap(group => group.images.map((asset, index) => {
  const album = albumById.get(group.album);
  return {id:group.album+'-'+index, album:album.id, source:album.source, date:group.date,
    time:group.inferred ? '' : String(20-index*2).padStart(2,'0')+':'+String(index*7%60).padStart(2,'0'),
    timeSource:group.inferred ? '相册目录中的日期' : '拍摄时间',
    asset, ratio:D.dimensions[asset][0]/D.dimensions[asset][1],
    name:group.inferred?'DSC_'+String(index+1).padStart(4,'0')+'.jpg':'IMG_'+group.date.replaceAll('-','')+'_'+String(index+1).padStart(3,'0')+'.jpg'};
})).sort((a,b) => b.date.localeCompare(a.date)||b.time.localeCompare(a.time)||a.id.localeCompare(b.id));
const state = {
  route:'', source:'', query:'', mode:'events',
  scenario:new URLSearchParams(location.search).get('scenario') || 'normal',
  favorites:new Set(['jinan-0','island-0','home-0']),
  displayed:[], viewer:[], selected:0, allCollection:false, scroll:{}, activeMonth:''
};
const e = value => String(value).replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const icon = name => '<svg aria-hidden="true"><use href="#i-'+name+'"/></svg>';
const imageUrl = photo => 'assets/'+photo.asset+'.jpg';
function dateText(date) {
  const [year,month,day] = date.split('-').map(Number);
  return year+'年'+month+'月'+day+'日';
}
function monthText(month) {
  const [year,value] = month.split('-');
  return year+'年'+Number(value)+'月';
}
function sourceName(id) { return D.sources.find(source => source.id === id)?.name || ''; }
function descendants(id) {
  return [id,...D.albums.filter(album => album.parent === id).flatMap(album => descendants(album.id))];
}
function selectedPhotos() {
  if (state.scenario === 'empty') return [];
  let items = state.scenario === 'scanning' ? photos.slice(0,14) : photos;
  if (state.source) items = items.filter(photo => photo.source === state.source);
  if (state.query) {
    const query = state.query.toLowerCase();
    items = items.filter(photo => {
      const album = albumById.get(photo.album);
      return [photo.name,photo.date,dateText(photo.date),album.title,album.folder,sourceName(photo.source),albumById.get(album.parent)?.title || ''].join(' ').toLowerCase().includes(query);
    });
  }
  return items;
}
function albumPhotos(id) {
  const ids = new Set(descendants(id));
  return selectedPhotos().filter(photo => ids.has(photo.album));
}
function navigate(route) {
  state.scroll[state.route] = window.scrollY;
  if (route === state.route) { render(); return; }
  location.hash = route;
}
function heading(title, subtitle, controls='', breadcrumbs='') {
  $('page-heading').innerHTML = (breadcrumbs ? '<nav class="breadcrumbs" aria-label="当前位置">'+breadcrumbs+'</nav>' : '')+
    '<div class="page-title"><div><h1>'+e(title)+'</h1><p>'+e(subtitle)+'</p></div><div class="page-controls">'+controls+'</div></div>';
}
function pageLabel(route) {
  return route === 'favorites' ? 'favorites' : /^(albums|album\/|collection\/|year\/)/.test(route) ? 'albums' : 'photos';
}
function updateNavigation() {
  document.querySelectorAll('[data-page]').forEach(link => {
    const active = link.dataset.page === pageLabel(state.route);
    link.classList.toggle('active',active);
    if (active) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current');
  });
  $('nav-photo-count').textContent = state.scenario === 'empty' ? '0' : photos.length;
  $('nav-favorite-count').textContent = state.favorites.size || '';
  $('source-label').textContent = state.source ? sourceName(state.source) : '全部照片来源';
  $('sidebar-source-label').textContent = state.scenario === 'empty' ? '连接照片来源' : '2 个照片来源';
}
function monthControl(items) {
  if (!items.length) return '';
  return '<button class="month-jump" data-action="months">'+icon('calendar')+'<span id="current-month">'+e(monthText(items[0].date.slice(0,7)))+'</span>'+icon('chevron')+'</button>';
}
function showBanner() {
  const banner = $('status-banner');
  banner.hidden = !['scanning','offline'].includes(state.scenario);
  if (banner.hidden) return;
  if (state.scenario === 'scanning') banner.innerHTML = '<span class="scanning-dot"></span><div><strong>正在整理你的照片</strong><span>已发现 14 张，更多回忆会陆续出现。可以继续浏览。</span></div><button data-action="finish-scan">查看整理进度</button>';
  else banner.innerHTML = icon('info')+'<div><strong>家庭相册的目录暂时离线</strong><span>照片记录和已有预览会保留。连接磁盘后可重新检查。</span></div><button data-action="reconnect">重试连接</button>';
}
function emptyState(kind) {
  const copy = {
    library:['给回忆一个入口','连接电脑上的照片目录。原图留在原位，不用上传或复制。','连接照片目录','sources'],
    search:['暂时没有找到这段回忆','换一个照片名、相册名或日期试试。','清除搜索','clear-search'],
    favorites:['把喜欢的瞬间，留在这里','点亮照片上的爱心，下次就能在这里找到。','去看看照片','browse-photos'],
    album:['这个来源还没有相册','有照片的文件夹会在这里成为相册。','查看所有来源','all-sources']
  }[kind];
  $('content').innerHTML = '<section class="empty-state"><img src="assets/luz.svg" alt="" width="64" height="64"><h2>'+copy[0]+'</h2><p>'+copy[1]+'</p><button class="primary" data-action="'+copy[3]+'">'+copy[2]+'</button></section>';
}
function photoMarkup(photo) {
  const liked = state.favorites.has(photo.id);
  const album = albumById.get(photo.album);
  return '<figure class="photo-tile" data-ratio="'+photo.ratio+'"><button class="photo-open" data-photo="'+photo.id+'" aria-label="查看 '+e(photo.name)+'"><img src="'+imageUrl(photo)+'" width="'+D.dimensions[photo.asset][0]+'" height="'+D.dimensions[photo.asset][1]+'" loading="lazy" decoding="async" alt="'+e(album.title+' · 示例照片')+'"></button><button class="photo-heart '+(liked?'liked':'')+'" data-favorite="'+photo.id+'" aria-label="'+(liked?'取消收藏':'收藏')+' '+e(photo.name)+'" aria-pressed="'+liked+'">'+icon('heart')+'</button></figure>';
}
let monthObserver;
function renderPhotoGroups(items, target=$('content')) {
  state.displayed = items;
  if (!items.length) { emptyState(state.scenario==='empty'?'library':state.query?'search':state.route==='favorites'?'favorites':'album'); return; }
  let html = '', currentMonth = '';
  const dates = [...new Set(items.map(photo => photo.date))];
  for (const date of dates) {
    const group = items.filter(photo => photo.date === date);
    const month = date.slice(0,7);
    if (month !== currentMonth) {
      currentMonth = month;
      html += '<div class="month-heading" id="month-'+month+'" data-month-section="'+month+'"><h2>'+e(monthText(month))+'</h2><span>'+items.filter(photo => photo.date.startsWith(month)).length+' 张</span></div>';
    }
    const week = new Date(date+'T12:00:00').toLocaleDateString('zh-CN',{weekday:'long'});
    const albums = [...new Set(group.map(photo => photo.album))];
    const album = albumById.get(albums[0]);
    html += '<section class="day-group"><div class="day-heading"><h3>'+Number(date.slice(5,7))+'月'+Number(date.slice(8))+'日 <span>'+week+'</span></h3><div>'+ (albums.length===1 ? '<button class="day-album" data-nav="'+(album.kind==='collection'?'collection/':'album/')+album.id+'">'+e(album.title)+icon('next')+'</button>' : '<span class="day-total">'+group.length+' 张照片</span>')+'</div></div><div class="photo-flow">'+group.map(photoMarkup).join('')+'</div></section>';
  }
  target.innerHTML = html;
  requestAnimationFrame(layoutFlows);
}
function layoutFlows() {
  document.querySelectorAll('.photo-flow').forEach(flow => {
    const tiles = [...flow.querySelectorAll('.photo-tile')];
    const width = flow.clientWidth;
    if (!width) return;
    const target = innerWidth<600 ? 145 : innerWidth<1100 ? 185 : 212;
    const gap = innerWidth<=720 ? 4 : 6;
    let row = [], ratio = 0;
    const fragment = document.createDocumentFragment();
    const finish = last => {
      if (!row.length) return;
      const height = Math.min(last ? target : 280,(width-gap*(row.length-1))/ratio);
      const line = document.createElement('div');
      line.className='photo-row';
      line.style.height=height+'px';
      for (const tile of row) {
        tile.style.width=(Number(tile.dataset.ratio)*height)+'px';
        line.append(tile);
      }
      fragment.append(line);
      row=[]; ratio=0;
    };
    let offset=0;
    while(offset<tiles.length) {
      let count=0,sum=0;
      while(offset+count<tiles.length && sum*target+gap*Math.max(0,count-1)<width) {
        sum+=Number(tiles[offset+count].dataset.ratio);count++;
      }
      if(offset+count<tiles.length || sum*target>width) {
        const candidates=Array.from({length:count},(_,index)=>index+1);
        if(tiles.length-offset-count===1)candidates.push(count+1);
        const score=size=>{
          const total=tiles.slice(offset,offset+size).reduce((value,tile)=>value+Number(tile.dataset.ratio),0);
          const height=(width-gap*(size-1))/total;
          return Math.abs(height-target)+(tiles.length-offset-size===1?target*.55:0)+(height>280?height:0)+(height<target*.7?(target-height)*2:0);
        };
        count=candidates.sort((a,b)=>score(a)-score(b))[0];
      }
      row=tiles.slice(offset,offset+count);
      ratio=row.reduce((value,tile)=>value+Number(tile.dataset.ratio),0);
      offset+=count;finish(offset===tiles.length);
    }
    flow.replaceChildren(fragment);
  });
}
function renderTimeline(items) {
  const months = [...new Set(items.map(photo => photo.date.slice(0,7)))];
  $('timeline').hidden = !months.length;
  document.body.classList.toggle('has-timeline',months.length>0);
  let year='';
  $('timeline').innerHTML = '<span class="timeline-top">时光轴</span>'+months.map(month => {
    let output='';
    if (month.slice(0,4)!==year) {year=month.slice(0,4);output+='<button class="timeline-year" data-month="'+month+'">'+year+'</button>';}
    return output+'<button class="timeline-month" data-month="'+month+'" aria-label="跳转到'+monthText(month)+'"><i></i><span>'+Number(month.slice(5))+'月</span></button>';
  }).join('');
  if (monthObserver) monthObserver.disconnect();
  monthObserver=new IntersectionObserver(updateCurrentMonth,{rootMargin:'-120px 0px -40% 0px'});
  document.querySelectorAll('[data-month-section]').forEach(node => monthObserver.observe(node));
  updateCurrentMonth();
}
function updateCurrentMonth() {
  const sections=[...document.querySelectorAll('[data-month-section]')];
  if (!sections.length) return;
  let current=sections[0];
  for (const section of sections) {if(section.getBoundingClientRect().top<=170)current=section;}
  if(window.scrollY>0&&window.scrollY+innerHeight>=document.documentElement.scrollHeight-8)current=sections[sections.length-1];
  state.activeMonth=current.dataset.monthSection;
  document.querySelectorAll('.timeline-month').forEach(node=>{
    const active=node.dataset.month===state.activeMonth;
    node.classList.toggle('current',active);
    if(active)node.setAttribute('aria-current','date');else node.removeAttribute('aria-current');
  });
  if($('current-month'))$('current-month').textContent=monthText(state.activeMonth);
}
function jumpMonth(month) {
  const target=$('month-'+month);
  if($('month-dialog').open)$('month-dialog').close();
  target?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});
}
function showMonths() {
  const months=[...new Set(state.displayed.map(photo=>photo.date.slice(0,7)))];
  let year='';
  $('month-options').innerHTML=months.map(month=>{
    let output='';
    if(year!==month.slice(0,4)){year=month.slice(0,4);output+='<h3>'+year+'年</h3>';}
    return output+'<button data-month="'+month+'" class="'+(state.activeMonth===month?'selected':'')+'"><span>'+Number(month.slice(5))+'月</span><small>'+state.displayed.filter(photo=>photo.date.startsWith(month)).length+' 张</small>'+icon('next')+'</button>';
  }).join('');
  $('month-dialog').showModal();
}
function coverMarkup(items, collection) {
  const cover=items[0];
  if(!cover)return '<div class="cover-placeholder">'+icon('albums')+'</div>';
  if(!collection)return '<img src="'+imageUrl(cover)+'" alt="" loading="lazy">';
  const choices=items.filter((photo,index,all)=>all.findIndex(item=>item.asset===photo.asset)===index).slice(0,3);
  while(choices.length<3)choices.push(cover);
  return '<div class="collection-mosaic">'+choices.map(photo=>'<img src="'+imageUrl(photo)+'" alt="" loading="lazy">').join('')+'</div>';
}
function albumCard(album) {
  const items=albumPhotos(album.id);
  const children=D.albums.filter(child=>child.parent===album.id&&albumPhotos(child.id).length);
  const collection=album.kind==='collection';
  return '<article class="album-card"><button class="album-card-link" data-nav="'+(collection?'collection/':'album/')+album.id+'" aria-label="打开'+e(album.title)+(collection?'合集':'相册')+'"><div class="album-cover '+(collection?'is-collection':'')+'">'+coverMarkup(items,collection)+(collection?'<span class="cover-badge">'+icon('albums')+'合集 · '+children.length+' 个相册</span>':'')+'</div><h2 title="'+e(album.folder)+'">'+e(album.title)+'</h2><p><span>'+album.date.replaceAll('-','.')+'</span><i>·</i><span>'+items.length+' 张照片</span></p>'+(!state.source?'<small class="album-source">'+e(sourceName(album.source))+'</small>':'')+'</button></article>';
}
function renderAlbums(year='') {
  let albums=D.albums.filter(album=>!album.parent&&albumPhotos(album.id).length);
  if(year)albums=albums.filter(album=>album.date.startsWith(year));
  albums.sort((a,b)=>b.date.localeCompare(a.date)||a.id.localeCompare(b.id));
  const controls=!year?'<div class="segmented" aria-label="相册浏览方式"><button data-mode="events" aria-pressed="'+(state.mode==='events')+'">按活动</button><button data-mode="years" aria-pressed="'+(state.mode==='years')+'">按年份</button></div>':'';
  const breadcrumbs=year?'<button data-nav="albums">全部相册</button>'+icon('next')+'<span>'+year+'年</span>':'';
  heading(year?year+'年的相册':'相册',state.mode==='years'&&!year?'按年份，慢慢翻阅这些回忆。':albums.length+' 个相册与合集 · 新的回忆在前面',controls,breadcrumbs);
  if(!albums.length){emptyState(state.scenario==='empty'?'library':state.query?'search':'album');return;}
  if(state.mode==='years'&&!year) {
    const years=[...new Set(albums.map(album=>album.date.slice(0,4)))];
    $('content').innerHTML='<div class="album-grid">'+years.map(value=>{
      const members=albums.filter(album=>album.date.startsWith(value));
      const items=members.flatMap(album=>albumPhotos(album.id));
      return '<article class="album-card"><button class="album-card-link" data-nav="year/'+value+'"><div class="album-cover">'+coverMarkup(items,true)+'<span class="year-cover-label">'+value+'</span></div><h2>'+value+'年</h2><p>'+members.length+' 个相册与合集 <i>·</i> '+items.length+' 张照片</p></button></article>';
    }).join('')+'</div>';
  } else $('content').innerHTML='<div class="album-grid">'+albums.map(albumCard).join('')+'</div><p class="list-end">每一段回忆，都留在原来的目录里。</p>';
}
function renderAlbum(id) {
  const album=albumById.get(id);
  if(!album){navigate('albums');return;}
  const items=albumPhotos(id);
  const parent=albumById.get(album.parent);
  const crumbs='<button data-nav="albums">全部相册</button>'+icon('next')+(parent?'<button data-nav="collection/'+parent.id+'">'+e(parent.title)+'</button>'+icon('next'):'')+'<span>'+e(album.title)+'</span>';
  heading(album.title,dateText(album.date)+' · '+items.length+' 张照片 · '+sourceName(album.source),'<button class="text-button" data-nav="'+(parent?'collection/'+parent.id:'albums')+'">'+icon('arrow')+'返回'+(parent?'合集':'相册')+'</button>',crumbs);
  renderPhotoGroups(items);
}
function renderCollection(id) {
  const album=albumById.get(id);
  if(!album){navigate('albums');return;}
  const items=albumPhotos(id);
  const children=D.albums.filter(child=>child.parent===id&&albumPhotos(child.id).length).sort((a,b)=>b.date.localeCompare(a.date));
  const direct=selectedPhotos().filter(photo=>photo.album===id);
  const dateRange=items.length?dateText(items[items.length-1].date)+' — '+dateText(items[0].date):dateText(album.date);
  const crumbs='<button data-nav="albums">全部相册</button>'+icon('next')+'<span>'+e(album.title)+'</span>';
  heading(album.title,dateRange+' · '+children.length+' 个相册 · '+items.length+' 张照片',
    '<button class="'+(state.allCollection?'text-button':'primary')+'" data-action="collection-toggle">'+icon(state.allCollection?'albums':'photos')+(state.allCollection?'返回子相册':'查看全部照片')+'</button>',crumbs);
  if(!items.length){emptyState(state.query?'search':'album');return;}
  if(state.allCollection){renderPhotoGroups(items);return;}
  $('content').innerHTML='<p class="collection-note">'+e(album.description)+'</p><div class="section-label"><h2>旅程中的相册</h2><span>按日期从新到旧</span></div><div class="album-grid">'+children.map(albumCard).join('')+'</div>'+
    (direct.length?'<div class="section-label direct-label"><div><h2>旅途随拍</h2><p>直接放在合集目录中的照片，也留在这里。</p></div><span>'+direct.length+' 张</span></div><div class="photo-flow direct-photos">'+direct.map(photoMarkup).join('')+'</div>':'');
  state.displayed=items;
  requestAnimationFrame(layoutFlows);
}
function render() {
  const previous=state.route;
  const route=location.hash.slice(1)||'photos';
  if(route!==previous){state.scroll[previous]=window.scrollY;state.allCollection=false;state.route=route;}
  document.body.classList.remove('has-timeline');
  $('timeline').hidden=true;
  if(monthObserver)monthObserver.disconnect();
  if($('viewer').open)$('viewer').close();
  updateNavigation();showBanner();
  const items=selectedPhotos();
  if(route==='albums')renderAlbums();
  else if(route.startsWith('year/'))renderAlbums(route.split('/')[1]);
  else if(route.startsWith('collection/'))renderCollection(route.split('/')[1]);
  else if(route.startsWith('album/'))renderAlbum(route.split('/')[1]);
  else {
    const shown=route==='favorites'?items.filter(photo=>state.favorites.has(photo.id)):items;
    heading(route==='favorites'?'收藏':'照片',state.query?'找到 '+shown.length+' 张照片':route==='favorites'?'喜欢的瞬间，值得一看再看。':shown.length+' 张照片 · 留住光，也留住日常',monthControl(shown));
    renderPhotoGroups(shown);
    renderTimeline(shown);
  }
  if(route!==previous)requestAnimationFrame(()=>window.scrollTo({top:state.scroll[route]||0,behavior:'instant'}));
  if(parent!==window)parent.postMessage({type:'luz-design-route-changed',route},'*');
}
function showSources() {
  const empty=state.scenario==='empty';
  $('source-options').innerHTML=(!empty?'<button class="source-option '+(!state.source?'selected':'')+'" data-source=""><span class="source-option-icon">'+icon('photos')+'</span><span><strong>全部照片来源</strong><small>把所有回忆放在一起</small></span>'+(!state.source?icon('check'):'')+'</button>':'<p class="connect-copy">选择一个示例目录，体验连接后的照片浏览。</p>')+
    D.sources.map(source=>'<button class="source-option '+(state.source===source.id?'selected':'')+'" data-source="'+source.id+'"><span class="source-option-icon">'+icon('folder')+'</span><span><strong>'+e(source.name)+'</strong><small>'+e(source.path)+' · '+photos.filter(photo=>photo.source===source.id).length+' 张</small><em>'+((source.id==='family'&&state.scenario==='offline')?'目录离线 · 保留已有预览':'原图只读')+'</em></span>'+(state.source===source.id?icon('check'):icon('next'))+'</button>').join('');
  $('source-dialog').showModal();
}
function toast(text) {
  $('toast').textContent=text;$('toast').hidden=false;clearTimeout(toast.timer);
  toast.timer=setTimeout(()=>$('toast').hidden=true,2400);
}
function toggleFavorite(id) {
  if(state.favorites.has(id))state.favorites.delete(id);else state.favorites.add(id);
  document.querySelectorAll('[data-favorite="'+id+'"]').forEach(button=>{
    const liked=state.favorites.has(id);
    button.classList.toggle('liked',liked);button.setAttribute('aria-pressed',String(liked));
    button.setAttribute('aria-label',(liked?'取消收藏':'收藏')+' '+photos.find(photo=>photo.id===id).name);
  });
  updateNavigation();
  if($('viewer').open)updateViewerFavorite();
  else if(state.route==='favorites') {const scroll=window.scrollY;render();window.scrollTo({top:scroll,behavior:'instant'});}
  toast(state.favorites.has(id)?'已加入收藏':'已取消收藏');
}
function updateViewerFavorite() {
  const photo=state.viewer[state.selected];
  const liked=photo&&state.favorites.has(photo.id);
  $('viewer-favorite').classList.toggle('liked',liked);
  $('viewer-favorite').setAttribute('aria-pressed',String(!!liked));
  $('viewer-favorite').setAttribute('aria-label',liked?'取消收藏照片':'收藏照片');
}
function showPhoto(id) {
  state.viewer=state.displayed.length?state.displayed:selectedPhotos();
  state.selected=state.viewer.findIndex(photo=>photo.id===id);
  if(state.selected<0)return;
  $('photo-details').hidden=true;
  document.querySelector('[data-action="details"]').setAttribute('aria-expanded','false');
  updateViewer();
  $('viewer').showModal();
}
function updateViewer() {
  const photo=state.viewer[state.selected],album=albumById.get(photo.album);
  $('viewer-name').textContent=album.title;
  $('viewer-date').textContent=dateText(photo.date)+(photo.time?' · '+photo.time:'');
  $('viewer-image').src=imageUrl(photo);
  $('viewer-image').alt=album.title+' · '+photo.name;
  $('viewer-position').textContent=(state.selected+1)+' / '+state.viewer.length;
  document.querySelector('[data-step="-1"]').disabled=state.selected===0;
  document.querySelector('[data-step="1"]').disabled=state.selected===state.viewer.length-1;
  $('viewer-offline').hidden=!(photo.source==='family'&&state.scenario==='offline');
  $('photo-details').innerHTML='<h2>照片信息</h2><dl><dt>文件名</dt><dd>'+e(photo.name)+'</dd><dt>日期</dt><dd>'+dateText(photo.date)+(photo.time?' '+photo.time:'')+'</dd><dt>时间来源</dt><dd>'+photo.timeSource+(photo.time?'':' · 仅日期')+'</dd><dt>相册</dt><dd>'+e(album.folder)+'</dd><dt>照片来源</dt><dd>'+e(sourceName(photo.source))+'</dd></dl><p>原图只读，浏览与收藏不会修改文件。</p>';
  updateViewerFavorite();
}
function stepPhoto(step) {
  const next=state.selected+step;
  if(next<0||next>=state.viewer.length)return;
  state.selected=next;updateViewer();
}
document.addEventListener('click',event=>{
  if(event.target.closest('.brand,.mobile-brand')){event.preventDefault();state.scroll.photos=0;if(state.route==='photos')window.scrollTo({top:0,behavior:'instant'});else navigate('photos');return;}
  const close=event.target.closest('[data-close]');if(close){$(close.dataset.close).close();return;}
  const favorite=event.target.closest('[data-favorite]');if(favorite){toggleFavorite(favorite.dataset.favorite);return;}
  const photo=event.target.closest('[data-photo]');if(photo){showPhoto(photo.dataset.photo);return;}
  const link=event.target.closest('[data-nav]');if(link){navigate(link.dataset.nav);return;}
  const mode=event.target.closest('[data-mode]');if(mode){state.mode=mode.dataset.mode;render();return;}
  const month=event.target.closest('[data-month]');if(month){jumpMonth(month.dataset.month);return;}
  const source=event.target.closest('[data-source]');
  if(source){state.source=source.dataset.source;if(state.scenario==='empty')state.scenario='normal';state.scroll={};$('source-dialog').close();render();window.scrollTo({top:0});return;}
  const step=event.target.closest('[data-step]');if(step){stepPhoto(Number(step.dataset.step));return;}
  const action=event.target.closest('[data-action]')?.dataset.action;
  if(action==='sources')showSources();
  if(action==='months')showMonths();
  if(action==='search'){document.body.classList.toggle('search-open');if(document.body.classList.contains('search-open'))$('search').focus();}
  if(action==='clear-search'){state.query=$('search').value='';render();}
  if(action==='browse-photos')navigate('photos');
  if(action==='all-sources'){state.source='';render();}
  if(action==='collection-toggle'){state.allCollection=!state.allCollection;renderCollection(state.route.split('/')[1]);window.scrollTo({top:0});}
  if(action==='finish-scan')toast('已发现 14 张照片，正在继续扫描');
  if(action==='reconnect'){state.scenario='normal';render();toast('示例来源已重新连接');}
  if(action==='details'){$('photo-details').hidden=!$('photo-details').hidden;event.target.closest('button').setAttribute('aria-expanded',String(!$('photo-details').hidden));}
});
$('viewer-favorite').onclick=()=>toggleFavorite(state.viewer[state.selected].id);
$('viewer').addEventListener('close',()=>{if(state.route==='favorites')requestAnimationFrame(()=>{const scroll=window.scrollY;render();window.scrollTo({top:scroll,behavior:'instant'});});});
document.addEventListener('keydown',event=>{
  if(!$('viewer').open)return;
  if(event.key==='ArrowRight'){event.preventDefault();stepPhoto(1);}
  if(event.key==='ArrowLeft'){event.preventDefault();stepPhoto(-1);}
});
let touchX=null;
$('viewer-image').addEventListener('touchstart',event=>{touchX=event.touches.length===1?event.touches[0].clientX:null;},{passive:true});
$('viewer-image').addEventListener('touchend',event=>{if(touchX!==null&&event.changedTouches.length===1){const delta=event.changedTouches[0].clientX-touchX;if(Math.abs(delta)>60)stepPhoto(delta>0?-1:1);}touchX=null;},{passive:true});
let searchTimer,resizeTimer;
$('search').addEventListener('input',()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{state.query=$('search').value.trim();state.scroll={};render();window.scrollTo({top:0});},160);});
window.addEventListener('hashchange',render);
window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(layoutFlows,80);});
window.addEventListener('scroll',updateCurrentMonth,{passive:true});
window.addEventListener('message',event=>{
  if(event.source!==parent||event.data?.type!=='luz-design-route')return;
  if(['photos','albums','collection/thailand'].includes(event.data.route))navigate(event.data.route);
});
render();
